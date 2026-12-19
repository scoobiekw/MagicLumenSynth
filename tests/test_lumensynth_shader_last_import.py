"""Scan and Import leads into the Shader manager (scoobiekw/MagicLumenSynth#479, design: #267,
docs/adr/0012): an import records the module ids it brought in as the last import, in the Shaders
folder's library.json beside the marks; the manager's Last import filter lists those until the next
import replaces them, and the Import dialog's Review in Shader manager opens the pane on it."""
import json
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")

from lumensynth import Host  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_import  # noqa: E402
from lumensynth import shader_manager  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
FLAT = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(%s); }\n'
TABS = json.dumps({"name": "Toy", "shadertoy_tabs": {"Image": "void mainImage(out vec4 c, in vec2 f) { c = vec4(1.0); }"}})


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def places(tmp_path, monkeypatch):
    """Two places: a pack of ISF shaders (a folder made for them, copied whole) and Downloads."""
    pack, down = tmp_path / "Pack", tmp_path / "Downloads"
    for name in ("Blur", "Glow", "Wave"):
        write(pack / f"{name}.fs", FLAT % "0.1")
    write(pack / "Wave.vs", "void main() {}")                             # goes with Wave: no module
    write(pack / "notes.txt", "kept with them")
    write(down / "Tear.fs", FLAT % "0.2")
    write(down / "a" / "Toy.json", TABS)
    found = [("ISF", "Pack", pack, True), *((k, "Downloads", down, False) for k in shader_folders.KINDS)]
    monkeypatch.setattr(shader_import, "places", lambda: found)
    return found


def offered(host):
    return {(p["kind"], p["name"]): p["id"] for p in host.import_shaders()}


def make_host(ctx, folder):
    return Host((32, 18), ctx=ctx, module_dirs=[TEST_MODULES], folder=str(folder))


def library(settings):
    return json.loads((shader_folders.root(settings) / shader_folders.MARKS).read_text(encoding="utf-8"))


def test_an_import_records_the_modules_it_brought_in_beside_the_marks(ctx, places, tmp_path):
    settings = tmp_path / "settings"
    write(shader_folders.root(settings) / shader_folders.MARKS,
          json.dumps({"hidden": ["isf_old"], "favourites": ["isf_fav"], "mine": 1}))
    with make_host(ctx, settings) as host:
        out = host.import_shaders([offered(host)[("ISF", "Pack")]])
        assert out["copied"] == 5                                            # 3 shaders, a .vs and the notes
        assert out["imported"] == ["isf_blur", "isf_glow", "isf_wave"]
    assert library(settings) == {"hidden": ["isf_old"], "favourites": ["isf_fav"], "mine": 1,
                                 "last_import": ["isf_blur", "isf_glow", "isf_wave"]}
    assert shader_folders.marks(shader_folders.root(settings))["last_import"] == {"isf_blur", "isf_glow", "isf_wave"}


def test_a_second_import_replaces_the_list_and_one_that_brings_nothing_in_keeps_it(ctx, places, tmp_path):
    settings = tmp_path / "settings"
    with make_host(ctx, settings) as host:
        ids = offered(host)
        host.import_shaders([ids[("ISF", "Pack")]])
        out = host.import_shaders([ids[("ISF", "Downloads")], ids[("Shadertoy", "Downloads")]])
        assert out["imported"] == ["isf_tear", "shadertoy_toy"]
        assert library(settings)["last_import"] == ["isf_tear", "shadertoy_toy"]
        again = host.import_shaders([ids[("ISF", "Pack")]])              # all in already: nothing new
        assert again == {"copied": 0, "imported": []}
        assert library(settings)["last_import"] == ["isf_tear", "shadertoy_toy"]


def test_a_damaged_library_json_doesnt_stop_the_import_and_is_left_as_it_is(ctx, places, tmp_path):
    settings = tmp_path / "settings"
    write(shader_folders.root(settings) / shader_folders.MARKS, '{"hidden": [],}')
    with make_host(ctx, settings) as host:
        out = host.import_shaders([offered(host)[("ISF", "Pack")]])
        assert out["imported"] == ["isf_blur", "isf_glow", "isf_wave"] and out["warning"]
    assert (shader_folders.root(settings) / shader_folders.MARKS).read_text(encoding="utf-8") == '{"hidden": [],}'


def test_a_copy_that_fails_keeps_what_came_in_before_it_as_the_last_import(ctx, places, tmp_path, monkeypatch):
    settings = tmp_path / "settings"
    copy = shader_import._copy_in

    def copy_in(src, dst):
        if "Wave" in str(src):
            raise OSError("the disk is full")                               # writing: not skipped
        return copy(src, dst)
    monkeypatch.setattr(shader_import, "_copy_in", copy_in)
    with make_host(ctx, settings) as host:
        with pytest.raises(OSError):
            host.import_shaders([offered(host)[("ISF", "Pack")]])
        assert "isf_blur" in host.registry.ids()                            # offered, not only on disk
    assert library(settings)["last_import"] == ["isf_blur", "isf_glow"]


def test_a_plugin_kept_as_a_folder_is_brought_in_by_a_file_copied_into_it(tmp_path):
    """A Mac plugin is a .bundle folder: the module's file is the folder, the files copied are in it."""
    bundle = tmp_path / "FFGL" / "Pack" / "Fx.bundle"

    class Registry:
        def ids(self):
            return ["ffgl_fx", "isf_old"]

        def file(self, mid):
            return {"ffgl_fx": str(bundle), "isf_old": str(tmp_path / "ISF" / "Old.fs")}[mid]

    host = type("H", (), {"registry": Registry(), "lock": threading.Lock()})()
    kept = [bundle / "Contents" / "MacOS" / "Fx", bundle / "Contents" / "Info.plist"]
    assert Host._brought_in(host, kept) == ["ffgl_fx"]


def test_the_last_import_filter_lists_exactly_the_shaders_imported(ctx, places, tmp_path):
    """Imported here (the places are this test's, not the computer's), then listed by the app."""
    needs_gl()
    settings = tmp_path / "settings"
    write(shader_folders.folders(settings)["ISF"] / "Mine.fs", FLAT % "0.5")    # in before the import
    with make_host(ctx, settings) as host:
        ids = offered(host)
        imported = host.import_shaders([ids[("ISF", "Pack")], ids[("Shadertoy", "Downloads")]])["imported"]
    assert imported == ["isf_blur", "isf_glow", "isf_wave", "shadertoy_toy"]
    app = App(settings)
    try:
        every = app.json("/api/shaders")
        assert every["last_import"] == 4 and len(every["shaders"]) == 5
        last = app.json("/api/shaders?last=1")
        assert sorted(e["id"] for e in last["shaders"]) == imported and last["total"] == 4
        assert all(e["last_import"] for e in last["shaders"])
        assert [e["id"] for e in app.json("/api/shaders?last=1&q=glow")["shaders"]] == ["isf_glow"]
        assert app.post("/api/shader_marks", {"ids": ["isf_wave"], "hidden": True})["ok"] is True
        assert sorted(e["id"] for e in app.json("/api/shaders?last=1")["shaders"]) == ["isf_blur", "isf_glow", "shadertoy_toy"]
        assert app.json("/api/shaders")["last_import"] == 3                    # as many as Last import lists
        assert len(app.json("/api/shaders?last=1&hidden=1")["shaders"]) == 4
        assert app.json("/api/shaders?hidden=1")["last_import"] == 4
    finally:
        app.close()
    assert library(settings) == {"hidden": ["isf_wave"], "favourites": [], "last_import": imported}


def test_no_last_import_offers_no_filter(tmp_path):
    needs_gl()
    settings = tmp_path / "settings"
    write(shader_folders.folders(settings)["ISF"] / "Mine.fs", FLAT % "0.5")
    app = App(settings)
    try:
        listed = app.json("/api/shaders")
        assert listed["last_import"] == 0 and len(listed["shaders"]) == 1
        assert app.json("/api/shaders?last=1")["shaders"] == []
    finally:
        app.close()


def test_marked_keeps_only_the_last_import_when_asked():
    found = [{"id": i, "name": i} for i in ("a", "b", "c")]
    marks = {"hidden": frozenset({"c"}), "favourites": frozenset(), "last_import": frozenset({"b", "c"})}
    assert [e["id"] for e in shader_manager.marked(found, marks, last=True)] == ["b"]
    assert [e["id"] for e in shader_manager.marked(found, marks, hidden=True, last=True)] == ["b", "c"]
    assert [e["id"] for e in shader_manager.marked(found, marks)] == ["a", "b"]
    assert [e["last_import"] for e in shader_manager.marked(found, marks)] == [False, True]


def test_the_import_dialog_offers_review_which_opens_the_pane_on_the_filter():
    page = open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8").read()
    assert "Review in Shader manager" in page
    assert "shaderManagerPanel.review()" in page and 'pane: "shaders"' in page
    assert "&last=1" in page and "Last import" in page
