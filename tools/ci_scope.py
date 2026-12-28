"""Whether a pull request changes only the docs, so CI can check those alone (.github/workflows/tests.yml).

    python tools/ci_scope.py             prints docs_only=true or docs_only=false for HEAD against HEAD^1
    python tools/ci_scope.py --tests     prints the tests that read the docs, which are then all that runs

Docs are the words, pictures and page styling under docs/, and the *.md files at the top of the repo.
Everything else gets the full run, also under docs/: a module's example, a Chataigne project.
"""
import re
import subprocess
import sys

DOCS = re.compile(r"docs/(?:.+/)?[^/]*\.(?:md|webp|png|jpe?g|svg|html|css|htaccess)|[^/]+\.md")

# Every test module that reads one of those files (tests/test_ci_scope.py finds them).
DOCS_TESTS = ("tests/test_docs_site.py", "tests/test_docs_writing_a_module.py", "tests/test_lumensynth_controller_layout.py",
              "tests/test_lumensynth_group_library.py", "tests/test_lumensynth_groups.py", "tests/test_lumensynth_iris.py",
              "tests/test_lumensynth_patch_guides.py", "tests/test_lumensynth_support.py", "tests/test_requirements.py")


def docs_only(changed):
    """Whether every path in `changed` is a doc. No change at all isn't: then the full run decides."""
    return bool(changed) and all(DOCS.fullmatch(path) for path in changed)


def changed_files():
    """The paths HEAD changes against its first parent (a pull request's base), a moved file's old one too."""
    out = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD"],
                         check=True, capture_output=True, encoding="utf-8").stdout
    return [path for path in out.split("\0") if path]


if __name__ == "__main__":
    print(" ".join(DOCS_TESTS) if "--tests" in sys.argv[1:] else f"docs_only={str(docs_only(changed_files())).lower()}")
