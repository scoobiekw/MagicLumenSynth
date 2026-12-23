"""The test files that name what a branch changes, to run before the full suite does.

    python -m pytest -n 8 -m "not timing" $(python tools/affected_tests.py)
    python tools/affected_tests.py --base origin/main       (the default), committed or not

A test file counts when it is changed itself, or names a changed module (`window` for
lumensynth/window.py), a script's page (`controller_page` or `page`), or a changed file. It is a
quick first look, not a proof: CI still runs everything. When no test names the change it prints
nothing, and pytest, given no files, runs them all.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = {"page": ("page_text", "page_probe"), "controller_page": ("controller_page", "controller_browser", "web_controller")}
SAYS_NOTHING = {"__init__", "__main__", "README", "manifest"}       # names most tests have, or none


def words(path):
    """What a test would name `path` by."""
    path = Path(path)
    if path.suffix in (".js", ".html"):
        return (path.name, *PAGES.get({"page.html": "page", "web_controller.html": "controller_page"}.get(path.name, path.parent.name), ()))
    if path.stem in SAYS_NOTHING:
        return (f"{path.parent.name}/{path.name}", path.parent.name) if path.stem == "manifest" else ()
    return (path.stem,)


def affected(changed, tests):
    """The names of `tests` ({name: text}) that `changed` paths touch, sorted."""
    named = {w for path in changed for w in words(path)}
    pattern = re.compile(r"(?<![\w])(?:" + "|".join(map(re.escape, sorted(named))) + r")(?!\w)") if named else None
    return sorted(n for n, text in tests.items() if n in changed or pattern and pattern.search(text))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default="origin/main")
    args = p.parse_args()
    sys.stdout.reconfigure(newline="\n")            # Git Bash's $(...) would keep the "\r" of each name

    def git(*rest):
        return subprocess.run(["git", "-C", str(ROOT), *rest], check=True, capture_output=True, encoding="utf-8").stdout
    since = git("merge-base", args.base, "HEAD").strip()
    changed = {*git("diff", "--name-only", since).split("\n"), *git("ls-files", "--others", "--exclude-standard").split("\n")} - {""}
    tests = {f"tests/{f.name}": f.read_text(encoding="utf-8") for f in (ROOT / "tests").glob("test_*.py")}
    print("\n".join(affected(changed, tests)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
