"""Every bundled patch (patches/*.json, bundled.py) comes with what the app shows of it, its
"description", and a guide for a user, docs/patches/<file>.md (scoobiekw/MagicLumenSynth#278):
what it teaches, how it's built, why, and something to try. docs/patches/README.md lists them all
in a suggested order. No GL: these read files."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import bundled  # noqa: E402
from lumensynth import milkdrop_sources  # noqa: E402
from lumensynth.manifest import RENAMED  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

GUIDES = os.path.join(ROOT, "docs", "patches")
SECTIONS = ("## What it teaches", "## How it's built", "## Why it's built that way", "## Try this")
LONGEST = 300           # characters: the app shows it in a tooltip and a small dialog


def patch_files():
    found = []
    for path in sorted(bundled.PATCHES_DIR.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc.get("name"), str) and doc["name"].strip():
            found.append((path.stem, doc))
    return found


def read_guide(stem):
    with open(os.path.join(GUIDES, stem + ".md"), encoding="utf-8") as f:
        return f.read()


def test_there_are_bundled_patches_to_check():
    assert len(patch_files()) >= 17


@pytest.mark.parametrize("stem, doc", patch_files(), ids=[s for s, _ in patch_files()])
def test_every_bundled_patch_has_a_short_description(stem, doc):
    text = doc.get("description")
    assert isinstance(text, str) and text.strip(), f"patches/{stem}.json has no description"
    assert len(text) <= LONGEST, f"patches/{stem}.json's description is {len(text)} characters; keep it to {LONGEST}"
    assert bundled.about(doc["name"]) == {"description": text.strip(), "guide": bundled.GUIDES + stem + ".md"}


@pytest.mark.parametrize("stem, doc", patch_files(), ids=[s for s, _ in patch_files()])
def test_every_bundled_patch_has_a_guide_saying_what_how_why_and_what_to_try(stem, doc):
    assert os.path.exists(os.path.join(GUIDES, stem + ".md")), f"patches/{stem}.json has no guide: docs/patches/{stem}.md"
    guide = read_guide(stem)
    assert guide.startswith("# "), f"docs/patches/{stem}.md starts with its title"
    assert f"patches/{stem}.json" in guide, f"docs/patches/{stem}.md names its patch file"
    for section in SECTIONS:
        assert re.search("^" + re.escape(section) + "$", guide, re.M), f"docs/patches/{stem}.md has no '{section}'"
    tries = guide.split("## Try this", 1)[1].split("\n## ", 1)[0]
    assert re.search(r"^- ", tries, re.M), f"docs/patches/{stem}.md's Try this has nothing to try"


def test_the_guides_index_lists_every_guide_and_no_other():
    index = read_guide("README")
    linked = re.findall(r"\]\(([a-z0-9_]+)\.md\)", index.split("## A suggested order", 1)[1].split("\n## ", 1)[0])
    stems = [s for s, _ in patch_files()]
    assert sorted(linked) == sorted(stems), "the suggested order lists each bundled patch once"
    on_disk = sorted(f[:-3] for f in os.listdir(GUIDES) if f.endswith(".md") and f != "README.md")
    assert on_disk == sorted(stems), "a guide for every bundled patch, and none for a patch that isn't one"


def test_descriptions_are_the_menus_tooltips():
    descriptions = bundled.descriptions()
    assert sorted(descriptions) == sorted(bundled.names())     # the starter rig too
    assert descriptions[bundled.STARTER] == bundled.STARTER_DESCRIPTION
    assert all(descriptions.values())


@pytest.mark.parametrize("stem, doc", patch_files(), ids=[s for s, _ in patch_files()])
def test_every_bundled_patch_names_a_known_category(stem, doc):
    # File > Open patch groups them, one submenu per category (scoobiekw/MagicLumenSynth#496)
    assert doc.get("category") in bundled.CATEGORIES, \
        f"patches/{stem}.json's \"category\" is {doc.get('category')!r}: one of {', '.join(bundled.CATEGORIES)}"


def test_the_categories_hold_every_bundled_patch_once_and_none_is_empty():
    grouped = bundled.categories()
    assert [c for c, _ in grouped] == list(bundled.CATEGORIES)
    listed = [n for _, names in grouped for n in names]
    assert sorted(listed) == sorted(bundled.names()) and len(listed) == len(set(listed))
    assert all(names for _, names in grouped)
    assert bundled.STARTER in dict(grouped)[bundled.STARTER_CATEGORY][:1]      # first of its own


def test_a_patch_file_without_a_known_category_still_opens_from_the_menu(tmp_path, monkeypatch):
    for stem, doc in (("a", {"name": "Plain"}), ("b", {"name": "Odd", "category": "Nowhere"}),
                      ("c", {"name": "Kept", "category": bundled.CATEGORIES[0]})):
        (tmp_path / f"{stem}.json").write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(bundled, "PATCHES_DIR", tmp_path)
    grouped = dict(bundled.categories())
    assert grouped[bundled.CATEGORIES[0]] == ["Kept"]
    assert grouped[bundled.OTHER] == ["Odd", "Plain"]
    (tmp_path / "a.json").write_text(json.dumps({"name": "Plain, renamed"}), encoding="utf-8")      # read again as it changes
    assert dict(bundled.categories())[bundled.OTHER] == ["Odd", "Plain, renamed"]


# Kept at an older version on purpose: the Studio's patch lays layer B over A as Magic Moire Studio does
# (test_lumensynth_patches.py holds it to that), which Alpha did until Mixer 0.4.0 made it a crossfade.
KEPT = {("magic_moire_studio", "blend"): "0.3.0", ("magic_moire_studio", "over_background"): "0.3.0"}


@pytest.mark.parametrize("stem, doc", patch_files(), ids=[s for s, _ in patch_files()])
def test_every_bundled_patch_runs_the_latest_modules(stem, doc):
    """A demo is read-only and always shows the modules as they are now: none of the app's own is
    pinned to a version, replaced, or set by a parameter or choice since renamed or retired; a
    MilkDrop preset it carries is pinned at the controls every preset has now. KEPT are the exceptions."""
    registry = Registry()
    for inst in doc["instances"]:
        where = f"patches/{stem}.json's {inst['id']}"
        assert inst["module"] not in RENAMED, f"{where}: {inst['module']} was replaced"
        carried = (doc.get("shaders") or {}).get(inst["module"])
        if carried:
            text = carried[inst.get("version") or max(carried)]
            if text["dialect"] == "milkdrop":
                assert inst.get("version") == milkdrop_sources.version(text["text"]), f"{where} is pinned to an old version"
            continue
        assert inst.get("version") == KEPT.get((stem, inst["id"])), f"{where} is pinned to {inst.get('version')}: leave it out, so it runs the latest"
        manifest = registry.get(inst["module"])
        for pid, value in (inst.get("params") or {}).items():
            p = manifest.parameter(pid)
            grown = re.fullmatch(r"[a-z_]+[0-9]+", pid)         # a port's of a row grown with its wires (opacity3)
            assert p is not None or grown, f"{where}: {inst['module']} has no parameter {pid} now"
            if p is not None and p.type == "choice":
                assert value in p.choices and value not in p.retired_choices, f"{where}: {pid} has no choice {value!r} now"
