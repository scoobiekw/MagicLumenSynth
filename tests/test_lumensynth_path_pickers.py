"""Every dialog field that takes a path has a picker (scoobiekw/MagicLumenSynth#263): Browse… beside
it opens the system's dialog through the app window (window.py), a file dialog for a file and a
folder dialog for a folder; the field stays for typing or pasting, and in a browser it's all there is.
And the folders added by hand that File > FFGL plugins scans and File > Import shaders looks in,
kept in the settings folder."""
import enum
import os
import re
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import settings  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_import  # noqa: E402
from lumensynth import window  # noqa: E402

# Every dialog field that takes a path: its id -> the WindowApi method its Browse… calls, and
# whether that is a folder's.
PATH_FIELDS = {
    "ffglPath": ("pick_plugin", False),         # File > FFGL plugins: a plugin file, copied in
    "ffglFolder": ("pick_folder", True),        # File > FFGL plugins: a folder of plugins to scan too
    "shaderPath": ("pick_shader", False),       # File > Add shader: a shader file by its path
    "importFolder": ("pick_folder", True),      # File > Import shaders: another folder to look in
    "shadersFolder": ("pick_folder", True),     # File > Settings: the Shaders folder (#266)
}


def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


def test_every_dialog_path_field_has_a_picker():
    text = page()
    made = dict(re.findall(r'pathField\("(\w+)", "(\w+)"', text))
    assert made == {k: pick for k, (pick, _) in PATH_FIELDS.items()}
    # no other field asks for a path: every text input with a path's placeholder (C:\...) or an id
    # naming a path or folder is made by pathField
    for m in re.finditer(r'\{type: "text"[^}]*\}', text):
        assert not re.search(r'C:\\\\|id: "\w*(Path|Folder)"', m.group(0)), m.group(0)
    for pick, _ in PATH_FIELDS.values():
        assert callable(getattr(window.WindowApi, pick, None)), pick


def test_a_browse_button_is_hidden_without_the_app_windows_picker():
    """In a browser (no window.pywebview) Browse… is hidden: the field is all there is."""
    body = re.search(r"function pathField\(.*?\n  \}\n", page(), re.S).group(0)
    assert "hidden: !(api && api[pick])" in body and "type: \"text\"" in body


class FakeDialogs:
    def __init__(self, chosen):
        self.chosen, self.asked = chosen, []

    def create_file_dialog(self, kind, **kw):
        self.asked.append(kind)
        return self.chosen


@pytest.fixture
def webview(monkeypatch):
    fake = types.ModuleType("webview")
    fake.FileDialog = enum.Enum("FileDialog", "OPEN SAVE FOLDER")
    monkeypatch.setitem(sys.modules, "webview", fake)
    return fake


@pytest.mark.parametrize("field", sorted(PATH_FIELDS))
def test_each_picker_opens_a_file_or_folder_dialog_and_gives_the_path_chosen(webview, field):
    pick, folder = PATH_FIELDS[field]
    api = window.WindowApi("http://127.0.0.1:1")
    api._window = FakeDialogs((r"C:\Somewhere\Chosen",))
    assert getattr(api, pick)() == r"C:\Somewhere\Chosen"
    assert api._window.asked == [webview.FileDialog.FOLDER if folder else webview.FileDialog.OPEN]
    api._window = FakeDialogs(None)                     # cancelled
    assert getattr(api, pick)() is None


# ------------------------------------------------------------------- the folders added by hand
def test_folders_added_by_hand_are_kept_once_each_and_can_be_removed(tmp_path):
    a, b = tmp_path / "A", tmp_path / "B"
    a.mkdir(), b.mkdir()
    keep = tmp_path / "settings"
    assert settings.read_folders(keep, "ffgl") == []
    settings.add_folder(keep, "ffgl", f'"{a}"')                  # pasted with quotes
    settings.add_folder(keep, "ffgl", str(b))
    again = os.path.normcase(str(a).upper()) if sys.platform == "win32" else str(a)    # case matters elsewhere
    settings.add_folder(keep, "ffgl", again + os.sep)            # the same one again
    assert settings.read_folders(keep, "ffgl") == [str(a), str(b)]
    assert settings.read_folders(keep, "import") == []           # each list its own
    with pytest.raises(ValueError):
        settings.add_folder(keep, "ffgl", str(tmp_path / "nowhere"))
    assert settings.remove_folder(keep, "ffgl", os.path.normcase(str(a))) == [str(b)]
    assert settings.read_folders(None, "ffgl") == []


def test_import_shaders_looks_in_a_folder_added_and_copies_from_it(monkeypatch, tmp_path):
    monkeypatch.setattr(shader_import, "places", lambda: [])     # not the machine's usual places
    keep, mine = tmp_path / "settings", tmp_path / "My ISF"
    (mine / "deep").mkdir(parents=True)
    (mine / "deep" / "Glow.fs").write_text('/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(1.0); }',
                                           encoding="utf-8")
    assert shader_import.scan(keep) == []
    settings.add_folder(keep, "import", str(mine))
    offered = shader_import.scan(keep)
    assert [(p["kind"], p["name"], p["files"]) for p in offered] == [("ISF", "My ISF", [os.path.join("deep", "Glow.fs")])]
    assert shader_import.bring_in(keep, {offered[0]["id"]}) == 1
    assert (shader_folders.folders(keep)["ISF"] / "My ISF" / "deep" / "Glow.fs").is_file()
    settings.remove_folder(keep, "import", str(mine))
    assert shader_import.scan(keep) == []


def test_a_folder_added_to_import_from_is_copied_into_a_folder_of_its_own(monkeypatch, tmp_path):
    """Two added folders of one name, and one named as a usual place, each get a name of their own."""
    down = tmp_path / "Downloads"
    monkeypatch.setattr(shader_import, "places", lambda: [("ISF", "Downloads", down, False)])
    keep = tmp_path / "settings"
    for f in (tmp_path / "a" / "Shaders", tmp_path / "b" / "Shaders", tmp_path / "c" / "Downloads"):
        f.mkdir(parents=True)
        (f / "Glow.fs").write_text('/*{"INPUTS": []}*/\nvoid main() {}', encoding="utf-8")
        settings.add_folder(keep, "import", str(f))
    names = {(p["name"], p["folder"]) for p in shader_import.scan(keep)}
    assert names == {("Shaders", str(tmp_path / "a" / "Shaders")), ("Shaders 2", str(tmp_path / "b" / "Shaders")),
                     ("Downloads 2", str(tmp_path / "c" / "Downloads"))}


def test_a_relative_folder_is_kept_as_where_it_was_when_added(tmp_path, monkeypatch):
    (tmp_path / "plugins").mkdir()
    monkeypatch.chdir(tmp_path)
    keep = tmp_path / "settings"
    assert settings.add_folder(keep, "ffgl", "plugins") == [str(tmp_path / "plugins")]
    assert settings.remove_folder(keep, "ffgl", str(tmp_path / "plugins")) == []
