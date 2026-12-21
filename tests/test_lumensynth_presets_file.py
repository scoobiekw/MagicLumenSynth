"""File > Export presets… and Import presets… (scoobiekw/MagicLumenSynth#146): every saved Preset as
one file, and adding the Presets of such a file, renaming a name in use and overwriting nothing."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import menu  # noqa: E402
from lumensynth.presets import FILE_FORMAT  # noqa: E402
from lumensynth.presets import FILE_KIND  # noqa: E402
from lumensynth.presets import Presets  # noqa: E402
from lumensynth.store import Library  # noqa: E402

MODULES = ["dial", "pattern"]


def preset(module, **params):
    return {"format": 1, "module": module, "version": "0.1.0", "params": params,
            "depth": {}, "per_beat": [], "mods": {}}


def keep(folder, module, name, doc):
    Library(os.path.join(folder, "presets", module)).write(name, doc)


def snapshot(folder):
    """Every file under the settings folder's presets, with its text."""
    out = {}
    for root, _, files in os.walk(os.path.join(folder, "presets")):
        for f in files:
            with open(os.path.join(root, f), encoding="utf-8") as fh:
                out[os.path.relpath(os.path.join(root, f), folder)] = fh.read()
    return out


def test_an_export_imports_on_another_computer_as_it_was(tmp_path):
    here, there = tmp_path / "here", tmp_path / "there"
    keep(here, "dial", "Low", preset("dial", level=0.1))
    keep(here, "pattern", "Red spiral", preset("pattern", spacing=0.02))
    text, filename = Presets(here).export_text()
    assert filename.endswith(".json")
    doc = json.loads(text)
    assert doc["kind"] == FILE_KIND and doc["format"] == FILE_FORMAT

    result = Presets(there).import_text(text, MODULES)

    assert result["skipped"] == []
    assert sorted((p["module"], p["as"]) for p in result["imported"]) == [("dial", "Low"), ("pattern", "Red spiral")]
    assert Presets(there).export_doc() == Presets(here).export_doc()
    assert Presets(there).names("pattern") == ["Default", "Red spiral"]


def test_a_name_in_use_comes_in_renamed_and_nothing_is_overwritten(tmp_path):
    here, there = tmp_path / "here", tmp_path / "there"
    keep(here, "pattern", "Red spiral", preset("pattern", spacing=0.5))
    keep(here, "pattern", "default", preset("pattern", spacing=0.7))
    keep(there, "pattern", "red spiral", preset("pattern", spacing=0.02))
    keep(there, "pattern", "Red spiral (2)", preset("pattern", spacing=0.03))
    text, _ = Presets(here).export_text()

    result = Presets(there).import_text(text, MODULES)

    assert {p["name"]: p["as"] for p in result["imported"]} == {"Red spiral": "Red spiral (3)", "default": "default (2)"}
    library = Presets(there).library("pattern")
    assert library.read("red spiral")["params"] == {"spacing": 0.02}
    assert library.read("Red spiral (2)")["params"] == {"spacing": 0.03}
    assert library.read("Red spiral (3)")["params"] == {"spacing": 0.5}
    assert library.read("default (2)")["params"] == {"spacing": 0.7}
    # importing the same file again adds copies again, still overwriting nothing
    again = Presets(there).import_text(text, MODULES)
    assert {p["as"] for p in again["imported"]} == {"Red spiral (4)", "default (3)"}


@pytest.mark.parametrize("text", [
    "not json",
    "[1, 2]",
    json.dumps({"presets": {}}),                                                  # no kind
    json.dumps({"kind": FILE_KIND, "presets": {}}),                               # no format
    json.dumps({"kind": FILE_KIND, "format": FILE_FORMAT + 1, "presets": {}}),    # a newer build's
    json.dumps({"kind": FILE_KIND, "format": 1, "presets": []}),
    json.dumps({"kind": FILE_KIND, "format": 1, "presets": {"dial": ["Low"]}}),
    json.dumps({"kind": FILE_KIND, "format": 1, "presets": {"../dial": {"Low": preset("dial")}}}),
    # a good Preset first, then one with a name that can't be a file name: neither is written
    json.dumps({"kind": FILE_KIND, "format": 1, "presets": {"dial": {"Fine": preset("dial"), "a/b": preset("dial")}}}),
    json.dumps({"kind": FILE_KIND, "format": 1, "presets": {"dial": {"Fine": preset("dial"), "Bad": 3}}}),
    json.dumps({"kind": FILE_KIND, "format": 1, "presets": {"dial": {"Theirs": preset("pattern")}}}),
    json.dumps({"kind": FILE_KIND, "format": 1, "presets": {"dial": {"Odd": {"params": [1]}}}}),
])
def test_a_malformed_file_is_refused_with_nothing_changed(tmp_path, text):
    keep(tmp_path, "dial", "Low", preset("dial", level=0.1))
    before = snapshot(tmp_path)
    with pytest.raises(ValueError):
        Presets(tmp_path).import_text(text, MODULES)
    assert snapshot(tmp_path) == before


def test_presets_of_a_module_this_copy_doesnt_have_are_skipped_and_listed(tmp_path):
    doc = {"kind": FILE_KIND, "format": 1,
           "presets": {"dial": {"Low": preset("dial", level=0.1)},
                       "warp_drive": {"Fast": preset("warp_drive"), "Slow": preset("warp_drive")}}}

    result = Presets(tmp_path).import_text(json.dumps(doc), MODULES)

    assert result["imported"] == [{"module": "dial", "name": "Low", "as": "Low"}]
    assert result["skipped"] == [{"module": "warp_drive", "presets": 2}]
    assert not os.path.exists(tmp_path / "presets" / "warp_drive")


def test_an_export_with_no_presets_is_an_empty_presets_file(tmp_path):
    assert Presets(tmp_path).export_doc() == {"kind": FILE_KIND, "format": FILE_FORMAT, "presets": {}}
    with pytest.raises(ValueError):
        Presets(None).import_text(json.dumps({"kind": FILE_KIND, "format": 1, "presets": {"dial": {"A": preset("dial")}}}),
                                  MODULES)


def test_the_file_menu_has_import_and_export_presets():
    items = menu._file({})
    actions = {i.get("action"): i for i in items}
    assert actions["presets_import"]["label"] == "Import presets…"
    assert actions["presets_export"]["label"] == "Export presets…"
    assert {"presets_import", "presets_export"} <= set(menu.ACTIONS)
    page = open(os.path.join(ROOT, "lumensynth", "page", "menus.js"), encoding="utf-8").read()
    assert "presets_import:" in page and "presets_export:" in page



def test_a_module_with_a_long_id_round_trips(tmp_path):
    long_id = "isf_" + "a" * 80          # module ids have no length cap, unlike Preset names
    keep(tmp_path / "here", long_id, "Wide", preset(long_id, size=2.0))
    text, _ = Presets(tmp_path / "here").export_text()
    result = Presets(tmp_path / "there").import_text(text, [long_id])
    assert result["imported"] == [{"module": long_id, "name": "Wide", "as": "Wide"}]
