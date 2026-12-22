"""docs/writing-a-module.md, the tutorial for writing a module, stays true: the example's files are
quoted as they are (test_lumensynth_scanlines.py runs them), every key a manifest can have is
explained, and the files and lines it points at exist. No GL: these read files."""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUOTED = ("docs/examples/scanlines.json", "docs/examples/scanlines/manifest.json",
          "docs/examples/scanlines/scanlines.frag", "tests/test_lumensynth_scanlines.py")
SHORT = {"manifest.py", "graph.py", "prelude.py", "services.py", "host.py", "touchosc_export.py"}   # in lumensynth/


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


TUTORIAL = read("docs/writing-a-module.md")


@pytest.mark.parametrize("path", QUOTED)
def test_the_tutorial_quotes_the_examples_file_as_it_is(path):
    blocks = re.findall(r"^```\w+\n(.*?)^```$", TUTORIAL, re.S | re.M)
    assert read(path) in blocks, f"docs/writing-a-module.md's copy of {path} differs from the file: change both"


def test_every_key_a_manifest_can_have_is_explained():
    keys = set(re.findall(r"""\b(?:raw|p|h)(?:\.get\(|\[)"(\w+)\"""", read("lumensynth/manifest.py")))
    assert {"id", "curve", "when_wired", "grows", "max_frames", "rests"} <= keys       # it finds them
    missing = sorted(k for k in keys if not re.search(rf'[`"]{k}[`"]', TUTORIAL))
    assert not missing, f"docs/writing-a-module.md doesn't explain the manifest's {missing}"


def test_what_the_tutorial_points_at_exists():
    cited = re.findall(r"`((?:[\w.-]+/)*[\w.-]+\.(?:py|frag)):(\d+)`", TUTORIAL)
    assert len(cited) > 40
    for path, line in cited:
        path = f"lumensynth/{path}" if path in SHORT else path
        assert int(line) <= read(path).count("\n"), f"{path}:{line}"
    for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", TUTORIAL):
        assert os.path.exists(os.path.join(ROOT, "docs", link)), link
    headings = {re.sub(r"[^\w -]", "", h).strip().lower().replace(" ", "-")
                for h in re.findall(r"^#+ (.+)$", TUTORIAL, re.M)}
    for anchor in re.findall(r"\]\(#([^)]+)\)", TUTORIAL):
        assert anchor in headings, anchor
