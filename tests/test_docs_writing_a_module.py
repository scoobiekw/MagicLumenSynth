"""docs/writing-a-module.md, the tutorial for writing a module, stays true: the example's files are
quoted as they are (test_lumensynth_scanlines.py runs them), every key a manifest can have is
explained, what it says the host puts in front of a shader is there, and what it points at exists. No GL: these read files."""
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth.manifest import GLSL_RESERVED  # noqa: E402
from lumensynth.manifest import HOST_UNIFORMS  # noqa: E402
from lumensynth.prelude import PRELUDE  # noqa: E402

QUOTED = ("docs/examples/scanlines.json", "docs/examples/scanlines/manifest.json",
          "docs/examples/scanlines/scanlines.frag", "tests/test_lumensynth_scanlines.py")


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


def in_repo(path):
    return path if "/" in path else f"lumensynth/{path}"


def test_what_the_tutorial_points_at_exists():
    assert not re.findall(r"`[\w./-]+\.(?:py|frag):\d+`", TUTORIAL), "line numbers go stale: name what decides it"
    named = re.findall(r"`(\w+)` in\s+`((?:[\w.-]+/)*[\w.-]+\.py)`", TUTORIAL)
    assert len(named) > 25
    for name, path in named:
        assert re.search(rf"\b{name}\b", read(in_repo(path))), f"{name} in {path}"
    for path in re.findall(r"`((?:lumensynth|tests|docs)/[\w./-]+\.(?:py|frag|json))`", TUTORIAL):
        if "scanlines" not in path:             # the reader makes those
            assert os.path.exists(os.path.join(ROOT, path)), path
    for link in re.findall(r"\]\((?!https:)([^)#]+)(?:#[^)]*)?\)", TUTORIAL):
        assert os.path.exists(os.path.join(ROOT, "docs", link)), link
    headings = {re.sub(r"[^\w -]", "", h).strip().lower().replace(" ", "-")
                for h in re.findall(r"^#+ (.+)$", TUTORIAL, re.M)}
    for anchor in re.findall(r"\]\(#([^)]+)\)", TUTORIAL):
        assert anchor in headings, anchor


def test_the_prelude_it_shows_is_the_hosts():
    shown = next(b for b in re.findall(r"^```glsl\n(.*?)^```$", TUTORIAL, re.S | re.M) if b.startswith("#version"))
    lines = PRELUDE.splitlines()
    declared = [x for x in lines if re.match(r"#version|const |uniform |\w+ lumen_\w+\(", x)]
    assert shown.splitlines() == declared


def test_it_names_every_id_the_host_keeps_for_itself():
    assert all(f"`{u}`" in TUTORIAL for u in HOST_UNIFORMS)
    easy = re.search(r"by\s+accident are (.*?)\.\n", TUTORIAL, re.S).group(1)
    assert set(re.findall(r"`(\w+)`", easy)) <= GLSL_RESERVED


def test_its_reading_between_pixels_is_twirls():
    snippet = next(b for b in re.findall(r"^```glsl\n(.*?)^```$", TUTORIAL, re.S | re.M) if b.startswith("vec4 tap("))
    assert snippet in read("lumensynth/modules/twirl/twirl.frag")
