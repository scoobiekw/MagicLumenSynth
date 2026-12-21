"""Export… and Import… on the Keys page (scoobiekw/MagicLumenSynth#457, docs/adr/0010): a keys file
is a format version, the Profile's name and only the performer's changes (keys and Mouse
navigation). Import replaces them all, after the page asks; a Profile this release hasn't falls
back to LumenSynth with the changes on top, and says so; a change naming an Action it hasn't is
left out and listed; a file that isn't a keys file is refused and changes nothing."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from key_dispatch import page  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth import window  # noqa: E402
from test_lumensynth_app import App  # noqa: E402

DRAG = "Drag to pan"


@pytest.fixture(autouse=True)
def defaults():
    keys.current.set({})
    yield
    keys.current.set({})


def row(model, action):
    return next(r for g in model["groups"] for r in g["actions"] if r["id"] == action)


def keys_in(model, action):
    return [k["binding"] for k in row(model, action)["keys"]]


def keys_file(**doc):
    return json.dumps({"kind": keys.FILE_KIND, "format": keys.FILE_FORMAT, **doc})


def kept(folder):
    with open(os.path.join(folder, settings.KEYS), encoding="utf-8") as f:
        return json.load(f)


# --- The file

def test_a_keys_file_is_a_format_the_profile_and_only_the_changes():
    keys.current.set({"graph_fit": ["G"]}, {"wheel": "pan"}, DRAG)
    doc = keys.export_doc()
    assert doc == {"kind": "magiclumensynth-keys", "format": 1, "profile": DRAG,
                   "changes": {"graph_fit": ["G"]}, "mouse": {"wheel": "pan"}}
    text, name = keys.export_text()
    assert json.loads(text) == doc and name.endswith(".json")


def test_nothing_changed_exports_the_profile_alone():
    assert keys.export_doc() == {"kind": keys.FILE_KIND, "format": 1, "profile": keys.PROFILE,
                                 "changes": {}, "mouse": {}}


def test_export_then_import_round_trips(tmp_path):
    """Exported from one copy (its own settings folder), imported into another: the same Profile,
    keys and Mouse navigation, kept in that one's settings."""
    first, second = tmp_path / "first", tmp_path / "second"
    a = App(first, None, "--no-gl")
    try:
        assert a.post("/api/keys", {"op": "add", "action": "graph_fit", "binding": "G", "old": "F"})["ok"]
        assert a.post("/api/keys", {"op": "clear", "action": "blackout", "binding": "Ctrl+Shift+B"})["ok"]
        assert a.post("/api/keys", {"op": "mouse", "choice": "wheel", "option": "pan"})["ok"]
        assert a.post("/api/keys", {"op": "profile", "profile": DRAG})["ok"]
        exported = a.post("/api/keys", {"op": "export"})
        assert exported["ok"] and exported["file"] == keys.FILE_NAME
        assert kept(first) == {k: v for k, v in json.loads(exported["text"]).items() if k not in ("kind", "format")}
    finally:
        a.close()
    keys.current.set({})
    b = App(second, None, "--no-gl")
    try:
        got = b.post("/api/keys", {"op": "import", "text": exported["text"]})
        assert got["ok"] and got["fell_back"] is None and got["skipped"] == []
        assert got["keys"]["profile"] == DRAG
        assert keys_in(got["keys"], "graph_fit") == ["G"] and keys_in(got["keys"], "blackout") == []
        assert got["mouse"]["wheel"] == "pan" and got["mouse"]["background_drag"] == "pan"
        assert next(t for t in got["table"] if t["id"] == "graph_fit")["keys"] == ["G"]
        assert kept(second) == {"profile": DRAG, "changes": {"graph_fit": ["G"], "blackout": []},
                                "mouse": {"wheel": "pan"}}
        assert json.loads(b.post("/api/keys", {"op": "export"})["text"]) == json.loads(exported["text"])
    finally:
        b.close()


def test_import_replaces_every_change_rather_than_adding_to_them(tmp_path):
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.post("/api/keys", {"op": "add", "action": "blackout", "binding": "F9"})["ok"]
        assert a.post("/api/keys", {"op": "mouse", "choice": "wheel", "option": "pan"})["ok"]
        got = a.post("/api/keys", {"op": "import", "text": keys_file(profile="LumenSynth",
                                                                      changes={"graph_fit": ["G"]})})
        assert got["ok"] and not row(got["keys"], "blackout")["changed"]
        assert got["mouse"]["wheel"] == keys.mouse_default("wheel")
        assert kept(tmp_path) == {"profile": "LumenSynth", "changes": {"graph_fit": ["G"]}, "mouse": {}}
    finally:
        a.close()


# --- What this release can't use

def test_a_profile_this_release_hasnt_falls_back_to_lumensynth_and_says_so():
    got = keys.import_text(keys_file(profile="Blender", changes={"graph_fit": ["G"]}, mouse={"wheel": "pan"}))
    assert got["profile"] == "LumenSynth" and got["fell_back"] == "Blender"
    assert got["changes"] == {"graph_fit": ["G"]} and got["mouse"] == {"wheel": "pan"}


def test_unknown_actions_and_choices_are_left_out_and_listed():
    got = keys.import_text(keys_file(profile="LumenSynth",
                                     changes={"graph_fit": ["G"], "teleport": ["Ctrl+T"], "blackout": ["Ctrl+Ctrl"]},
                                     mouse={"wheel": "pan", "tilt": "yes", "pan": "sideways"}))
    assert got["changes"] == {"graph_fit": ["G"]} and got["mouse"] == {"wheel": "pan"}
    skipped = {s["what"]: s["why"] for s in got["skipped"]}
    assert set(skipped) == {"teleport", keys.BY_ID["blackout"].label, "tilt", keys.MOUSE_BY_ID["pan"].label}
    assert "no such Action" in skipped["teleport"]
    assert all(skipped.values())


def test_the_app_reports_what_it_left_out(tmp_path):
    a = App(tmp_path, None, "--no-gl")
    try:
        got = a.post("/api/keys", {"op": "import", "text": keys_file(profile="Blender",
                                                                      changes={"teleport": ["T"], "graph_fit": ["G"]})})
        assert got["ok"] and got["fell_back"] == "Blender" and [s["what"] for s in got["skipped"]] == ["teleport"]
        assert got["keys"]["profile"] == "LumenSynth" and keys_in(got["keys"], "graph_fit") == ["G"]
        assert kept(tmp_path) == {"profile": "LumenSynth", "changes": {"graph_fit": ["G"]}, "mouse": {}}
    finally:
        a.close()


def test_an_imported_change_that_takes_a_profile_key_is_an_inherited_conflict(monkeypatch):
    """As #456's: the change wins, both rows show it, and the badge counts it."""
    monkeypatch.setitem(keys.PROFILES, "Test", {"about": "a test's", "keys": {"graph_bypass": ("G",)}, "mouse": {}})
    got = keys.import_text(keys_file(profile="Test", changes={"graph_fit": ["G"]}))
    keys.current.set(got["changes"], got["mouse"], got["profile"])
    model = keys.page()
    assert model["inherited"] == 1 and row(model, "graph_bypass")["lost"] == ["G"] and row(model, "graph_fit")["takes"]


# --- A file that won't do: refused, nothing changed

@pytest.mark.parametrize("text", [
    "not json {",
    json.dumps([1, 2]),
    json.dumps({"kind": "magiclumensynth-presets", "format": 1, "presets": {}}),
    json.dumps({"kind": keys.FILE_KIND, "profile": "LumenSynth", "changes": {}}),                  # no format
    keys_file(format=keys.FILE_FORMAT + 1, profile="LumenSynth", changes={}),                      # a newer release's
    keys_file(profile="LumenSynth", changes=["graph_fit", "G"]),
    keys_file(profile="LumenSynth", changes={}, mouse="pan"),
])
def test_a_malformed_file_is_refused_without_changing_anything(tmp_path, text):
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.post("/api/keys", {"op": "add", "action": "blackout", "binding": "F9"})["ok"]
        before, table = kept(tmp_path), keys.table()
        got = a.post("/api/keys", {"op": "import", "text": text})
        assert got["ok"] is False and got["error"]
        assert kept(tmp_path) == before and keys.table() == table
    finally:
        a.close()


def test_import_needs_the_files_text(tmp_path):
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.post("/api/keys", {"op": "import"})["ok"] is False
        assert a.post("/api/keys", {"op": "import", "text": {"kind": keys.FILE_KIND}})["ok"] is False
    finally:
        a.close()


# --- The page

def test_the_keys_page_has_export_and_import_and_asks_before_replacing():
    text = page()
    assert 'textContent: "Export…"' in text and 'textContent: "Import…"' in text
    assert 'api("/api/keys", {op: "export"})' in text and 'edit("import", {text})' in text
    assert "Replace your Profile and every change of yours" in text      # asked first
    assert "r.fell_back" in text and "r.skipped" in text                 # and said what happened
    assert "save_keys_file" in text and "open_keys_file" in text and "pickTextFile()" in text


def test_the_window_saves_and_opens_keys_files():
    assert callable(window.WindowApi.save_keys_file) and callable(window.WindowApi.open_keys_file)
    assert window.KEYS_FILE_TYPES[0].endswith("(*.json)")
