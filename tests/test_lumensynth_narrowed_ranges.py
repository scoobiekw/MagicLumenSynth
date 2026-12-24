"""Edit > Copy narrowed ranges and tools/narrowed_ranges.py (scoobiekw/MagicLumenSynth#907): the
Ranges a patch narrows as text, and chosen ones put in the module manifests, on copies of the
modules made here."""
import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

pytest.importorskip("moderngl")
import narrowed_ranges as tool  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from key_dispatch import page  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_menu import CTX  # noqa: E402
from test_lumensynth_menu import item  # noqa: E402
from test_lumensynth_menu import menu_of  # noqa: E402


def geo(n, **more):
    return {"id": f"geo{n}", "module": "geometry", **more}


AGREE = {"format": 1, "instances": [geo(1, range={"scale": [1, 3]}), geo(2, range={"scale": [1, 3]})]}
DIFFER = {"format": 1, "instances": [geo(1, range={"scale": [1, 3]}), geo(2, range={"scale": [0.5, 4]}),
                                     geo(3, range={"scale": [1, 3]}), geo(4)]}
MIXERS = {"format": 1, "wires": [],
          "instances": [{"id": "s", "module": "solid"}, {"id": "comp", "module": "compositor", "range": {"opacity1": [0, 0.5]}}]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def modules(tmp_path):
    """A modules folder of its own, with some of the app's modules."""
    folder = tmp_path / "modules"
    for name in ("geometry", "blur", "mixer", "mixer_0_1_0", "compositor", "solid"):
        shutil.copytree(os.path.join(MODULES_DIR, name), folder / name)
    return folder


@pytest.fixture
def run(tmp_path, modules, capsys):
    """run(patch, *arguments, bundled={file name: patch}) -> (exit status, what it printed)."""
    def go(patch, *args, bundled=None):
        patches = tmp_path / "patches"
        patches.mkdir(exist_ok=True)
        for name, doc in (bundled or {}).items():
            (patches / name).write_text(json.dumps(doc), encoding="utf-8")
        file = tmp_path / "mine.json"
        file.write_text(json.dumps(patch), encoding="utf-8")
        status = tool.main([str(file), *args], modules=modules, patches=patches)
        out = capsys.readouterr()
        return status, out.out + out.err
    return go


def texts(modules):
    return {p.parent.name: p.read_bytes() for p in modules.glob("*/manifest.json")}


def test_the_open_patchs_narrowed_ranges_as_text(ctx):
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch({"format": 1, "instances": [geo(1), geo(2)]})
        assert h.narrowed_ranges("Gig") == ""
        assert h.apply_control_message("/lumensynth/geo1/scale/range", [1, 3])
        assert h.apply_control_message("/lumensynth/geo2/scale/range", [1, 3])
        assert h.narrowed_ranges("Gig") == ("Narrowed ranges in Gig:\n"
                                            "geometry scale 0.1..10 -> 1..3 (2 of 2 instances)\n")


def test_instances_that_differ_are_counted_and_named(run):
    status, out = run(DIFFER)
    assert status == 0
    assert ("geometry scale 0.1..10 -> 1..3 (2 of 4 instances), 0.5..4 (1: geo2), whole range (1: geo4)") in out


def test_a_parameter_per_port_is_one_line_counting_its_ports(run):
    patch = {**MIXERS, "wires": [{"from": ["s", "picture"], "to": ["comp", "layer1"]}]}
    _, out = run(patch)
    assert "opacity 0..1 -> 0..0.5 (1 of 2 ports), whole range (1: comp opacity2)" in out


def test_the_menu_item_copies_it():
    found = item(menu_of(menu.build("main", CTX), "Edit"), "Copy narrowed ranges")
    assert found["action"] == "copy_narrowed_ranges" and "copy_narrowed_ranges" in menu.ACTIONS
    assert "copy_narrowed_ranges: async () =>" in page() and "/api/narrowed_ranges" in page()


def test_listing_writes_nothing(run, modules):
    before = texts(modules)
    assert run(AGREE)[0] == 0
    assert run(AGREE, "--write", "geometry.scale", "--dry-run")[0] == 0
    assert texts(modules) == before


def test_write_changes_only_the_chosen_range(run, modules):
    before = texts(modules)
    status, out = run(AGREE, "--write", "geometry.scale")
    assert status == 0 and "geometry.scale: 0.1..10 -> 1..3" in out
    after = texts(modules)
    was, now = before.pop("geometry").splitlines(), after.pop("geometry").splitlines()
    assert after == before
    changed = [(a, b) for a, b in zip(was, now, strict=True) if a != b]
    assert changed == [(a, a.replace(b"[0.1, 10]", b"[1, 3]")) for a in was if b'"id": "scale",' in a]
    assert load_manifest(modules / "geometry").parameter("scale").range == (1.0, 3.0)


@pytest.mark.parametrize("patch, word, says", [
    (DIFFER, "geometry.scale", "several ranges"),
    (AGREE, "geometry.scale=2..5", "default"),
    (AGREE, "geometry.scale=0.01..5", "only narrows"),
    (AGREE, "geometry.scale=3..1", "lowest first"),
    (AGREE, "geometry.pivot_x", "doesn't narrow it"),
    (AGREE, "geometry.nope=1..2", "no number called nope"),
    (AGREE, "geometry.flip_h=0..1", "no number called flip_h"),
    (AGREE, "geometry.mix=0.5..1", "the host adds Mix"),
    (AGREE, "nothing.at_all=0..1", "unknown module"),
    (AGREE, "blur.amount=0.2..1", "rests"),
])
def test_what_it_refuses_writes_nothing(run, modules, patch, word, says):
    before = texts(modules)
    status, out = run(patch, "--write", "geometry.pivot_y=0.2..0.8", word)      # the good one isn't written either
    assert status == 1 and says in out
    assert texts(modules) == before


def test_a_range_that_breaks_a_manifest_rule_is_refused(run, modules):
    path = modules / "geometry" / "manifest.json"
    raw = json.loads(path.read_text(encoding="utf-8"))      # a neutral value outside the new range
    raw["rests"] = {"scale": 5}
    path.write_text(json.dumps(raw), encoding="utf-8")
    before = texts(modules)
    status, out = run(AGREE, "--write", "geometry.scale")
    assert status == 1 and "neutral value" in out
    assert texts(modules) == before


def test_an_old_versions_range_isnt_taken_for_the_newest(run, modules):
    old = load_manifest(modules / "mixer_0_1_0")
    p = next(p for p in old.parameters if p.type == "float" and p.range[0] <= p.default <= p.range[1] * 0.75)
    patch = {"format": 1, "instances": [{"id": "m", "module": "mixer", "version": old.version,
                                         "range": {p.id: [p.range[0], p.range[1] * 0.75]}}]}
    before = texts(modules)
    status, out = run(patch, "--write", f"mixer.{p.id}")
    assert status == 1 and "kept unchanged" in out
    assert texts(modules) == before


def test_it_names_the_bundled_patches_a_cut_changes(run):
    lfo = {"scale": {"shape": "sine", "depth": 0.25}}
    status, out = run(AGREE, "--write", "geometry.scale", bundled={
        "value.json": {"instances": [geo(1, params={"scale": 5})]},
        "swing.json": {"instances": [geo(1, mods=lfo)]},
        "inside.json": {"instances": [geo(1, mods=lfo, range={"scale": [1, 2]})]},      # its own Range fits: as before
        "same.json": {"instances": [geo(1, params={"scale": 2})]}})
    assert status == 0
    assert "patches/value.json:\n    geo1 scale: value 5 -> 3" in out
    assert "patches/swing.json:\n    geo1 scale: modulator swings over 1..3, not 0.1..10" in out
    assert "Depth 0.25 -> 1.05" in out          # 0.25 of log(100) is 1.05 of log(3)
    assert "inside.json" not in out and "same.json" not in out


def test_every_manifest_of_the_app_can_be_rewritten():
    # each float's range, found in its manifest's text and put back halved
    for path in sorted(MODULES_DIR.glob("*/manifest.json")):
        text = path.read_text(encoding="utf-8")
        for p in json.loads(text).get("parameters", []):
            if p["type"] == "float":
                lo, hi = p["range"]
                new = json.loads(tool.rewritten(text, p["id"], (lo, (lo + hi) / 2)))
                assert next(q["range"] for q in new["parameters"] if q["id"] == p["id"]) == [lo, (lo + hi) / 2]


def test_the_bundled_patches_all_read():
    registry = Registry()
    for name, doc in tool.bundled().items():
        found, missing = tool.instances(doc, registry)
        assert found and not missing, name
