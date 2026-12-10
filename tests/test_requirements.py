"""The packages the app needs are listed once, in requirements/, and every one the builds bundle has
its licence in THIRD_PARTY_NOTICES.md, which travels inside every build."""
import glob
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTICES = os.path.join(ROOT, "THIRD_PARTY_NOTICES.md")


def packages(name):
    """The package names a requirements file lists, without versions, extras or comments."""
    with open(os.path.join(ROOT, "requirements", name), encoding="utf-8") as f:
        lines = [line.split("#")[0].strip() for line in f]
    return [re.split(r"[\[<>=!~; ]", line)[0] for line in lines if line]


def test_the_notices_are_utf8():
    with open(NOTICES, "rb") as f:
        f.read().decode("utf-8")        # raises at the first byte that isn't


@pytest.mark.parametrize("name", ["app-windows.txt", "app-macos.txt"])
def test_every_package_a_build_bundles_has_its_notice(name):
    with open(NOTICES, encoding="utf-8") as f:
        headings = {m.group(1).lower() for m in re.finditer(r"^#{2,3} (\S+)", f.read(), re.M)}
    missing = [p for p in packages(name) if p.lower() not in headings]
    assert not missing, f"no '## <name>' section in THIRD_PARTY_NOTICES.md for {missing}"


def test_installs_point_at_the_requirements_files():
    """A list of packages written out again somewhere drifts from requirements/ (glfw had to be
    added in seven places): the builds, CI, README and CLAUDE.md install with -r instead."""
    files = ["README.md", "CLAUDE.md", "build_lumensynth.bat", "build_lumensynth_mac.sh",
             *glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml"))]
    copies = []
    for path in files:
        with open(os.path.join(ROOT, path), encoding="utf-8") as f:
            copies += [f"{os.path.basename(path)}: {line.strip()}" for line in f
                       if re.search(r"pip install .*(?<!\[)\bnumpy\b", line)]
    assert not copies, "install from requirements/ (-r) instead of listing packages:\n" + "\n".join(copies)
