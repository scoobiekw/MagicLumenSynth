"""Delete in the Shader manager (scoobiekw/MagicLumenSynth#477, design: #267, docs/adr/0012): to the
recycle bin (send2trash, stubbed here), with a shader's companions; refused for a plugin that is
loaded or in the running patch, and for anything outside the Shaders folder. A patch that used a
deleted shader still opens from the text it carries."""
import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")

from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import shader_delete  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_shader_sort import FLAT  # noqa: E402
from test_lumensynth_shader_sort import LOGO  # noqa: E402
from test_lumensynth_shader_sort import PLUGIN  # noqa: E402
from test_lumensynth_shader_sort import TEST_MODULES  # noqa: E402
from test_lumensynth_shader_sort import fake_plugin  # noqa: E402
from test_lumensynth_shader_sort import files  # noqa: E402
from test_lumensynth_shader_sort import png  # noqa: E402
from test_lumensynth_shader_sort import write  # noqa: E402
from test_lumensynth_shaders import run  # noqa: E402
from test_lumensynth_shaders import shader_value  # noqa: E402


class Bin:
    """send2trash's stand-in: what it is given moves into a folder of its own."""

    def __init__(self, folder):
        self.folder, self.got = folder, []
        folder.mkdir(parents=True, exist_ok=True)

    def __call__(self, path):
        self.got.append(os.path.basename(path))
        shutil.move(str(path), str(self.folder / f"{len(self.got)}-{os.path.basename(path)}"))


@pytest.fixture
def trash(tmp_path, monkeypatch):
    stub = Bin(tmp_path / "recycle bin")
    monkeypatch.setattr(shader_delete, "send_to_trash", stub)
    return stub


def offered(items):
    """Every module id the add menu offers, in any submenu."""
    out = set()
    for i in items:
        if "module" in i:
            out.add(i["module"])
        out |= offered(i.get("items", []))
    return out


# ---------------------------------------------------------------------------- what goes
def test_an_isf_shader_goes_with_its_vertex_shader_and_images_but_not_one_another_reads(tmp_path, trash):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Logo.fs", LOGO % "img/red.png")
    write(where["ISF"] / "Logo.vs", "void main() { isf_vertShaderInit(); }\n")
    png(where["ISF"] / "img" / "red.png", (255, 0, 0))
    write(where["ISF"] / "Mark.fs", LOGO % "shared.png")
    write(where["ISF"] / "Stamp.fs", LOGO % "shared.png")
    png(where["ISF"] / "shared.png", (0, 255, 0))
    goes = shader_delete.delete(tmp_path, [(where["ISF"] / "Logo.fs", "ISF", "isf_logo"),
                                           (where["ISF"] / "Mark.fs", "ISF", "isf_mark")], trash=trash)
    assert sorted(p.name for p in goes) == ["Logo.fs", "Logo.vs", "Mark.fs", "red.png"]
    assert files(where["ISF"]) == ["Stamp.fs", "shared.png"]               # Stamp still reads it
    assert not (where["ISF"] / "img").exists()                             # left empty: gone too


def test_a_shader_in_a_folder_named_after_it_goes_with_the_whole_folder(tmp_path, trash):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Pack" / "Logo" / "Logo.fs", LOGO % "red.png")
    png(where["ISF"] / "Pack" / "Logo" / "red.png", (255, 0, 0))
    write(where["ISF"] / "Pack" / "Glow.fs", FLAT % "0.5")
    shader_delete.delete(tmp_path, [(where["ISF"] / "Pack" / "Logo" / "Logo.fs", "ISF", "isf_logo")], trash=trash)
    assert trash.got == ["Logo"]
    assert files(where["ISF"]) == ["Pack/Glow.fs"]


def test_a_folder_named_after_it_that_holds_another_shader_isnt_its_own(tmp_path, trash):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Logo" / "Logo.fs", FLAT % "1.0")
    write(where["ISF"] / "Logo" / "Other.fs", FLAT % "0.5")
    shader_delete.delete(tmp_path, [(where["ISF"] / "Logo" / "Logo.fs", "ISF", "isf_logo")], trash=trash)
    assert trash.got == ["Logo.fs"] and files(where["ISF"]) == ["Logo/Other.fs"]


def test_a_submenus_folder_left_empty_stays(tmp_path, trash):
    where = shader_folders.folders(tmp_path)
    write(where["MilkDrop"] / "Pack" / "Swirl.milk", "[preset00]\nzoom=1\n")
    shader_delete.delete(tmp_path, [(where["MilkDrop"] / "Pack" / "Swirl.milk", "MilkDrop", "milkdrop_swirl")], trash=trash)
    assert (where["MilkDrop"] / "Pack").is_dir() and not (where["MilkDrop"] / "Pack" / "Swirl.milk").exists()


# ---------------------------------------------------------------------------- refused
def test_anything_outside_the_shaders_folder_is_refused_and_nothing_goes(tmp_path, trash):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Glow.fs", FLAT % "0.5")
    added = tmp_path / "My plugins" / f"Glow{PLUGIN}"                      # a folder added in File > FFGL plugins (#263)
    fake_plugin(added)
    with pytest.raises(shader_delete.DeleteError, match="outside the Shaders folder.*only be hidden"):
        shader_delete.delete(tmp_path, [(where["ISF"] / "Glow.fs", "ISF", "isf_glow"),
                                        (added, "FFGL", "ffgl_glow")], trash=trash)
    with pytest.raises(shader_delete.DeleteError, match="outside"):        # nor a kind's own folder
        shader_delete.plan(tmp_path, [(where["ISF"], "ISF", "isf_glow")])
    assert trash.got == [] and (where["ISF"] / "Glow.fs").exists() and added.exists()


def test_a_plugin_loaded_or_used_by_the_running_patch_is_refused(tmp_path, trash):
    where = shader_folders.folders(tmp_path)
    dll = where["FFGL"] / "Pack" / f"Glow{PLUGIN}"
    fake_plugin(dll)
    item = [(dll, "FFGL", "ffgl_glow")]
    with pytest.raises(shader_delete.DeleteError, match="used by the running patch"):
        shader_delete.delete(tmp_path, item, running={"ffgl_glow"}, trash=trash)
    loaded = lambda p: os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(dll))   # noqa: E731
    with pytest.raises(shader_delete.DeleteError, match="loaded"):
        shader_delete.delete(tmp_path, item, loaded=loaded, trash=trash)
    assert trash.got == [] and dll.exists()
    shader_delete.delete(tmp_path, item, trash=trash)                      # neither: it goes
    assert trash.got == [dll.name] and not dll.exists()


# ---------------------------------------------------------------------------- the host
def test_the_host_deletes_rescans_and_a_patch_that_used_it_still_opens_from_its_text(tmp_path, trash):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Glow" / "Glow.fs", FLAT % "0.5")
    png(where["ISF"] / "Glow" / "unused.png", (0, 0, 0))
    write(where["ISF"] / "Keep.fs", FLAT % "1.0")
    ctx = standalone_context(330)
    try:
        with Host((32, 18), ctx=ctx, module_dirs=[TEST_MODULES], folder=str(tmp_path)) as host:
            host.load_patch({"instances": [{"id": "glow", "module": "isf_glow"}], "wires": []})
            run(host, 1)
            before = shader_value(host.read_output("glow")[0, 0, :3])
            saved = json.loads(json.dumps(host.patch()))
            host.load_patch({"instances": [], "wires": []})
            shader_folders.set_marks(shader_folders.root(tmp_path), ["isf_glow"], favourite=True)
            assert "isf_glow" in offered(node_graph.describe(host)["menu"])
            assert host.delete_shaders(["isf_glow"], dry=True) == [str(where["ISF"] / "Glow")]
            assert trash.got == []                                         # dry: nothing went
            host.delete_shaders(["isf_glow"])
            assert trash.got == ["Glow"] and files(where["ISF"]) == ["Keep.fs"]
            assert "isf_glow" not in offered(node_graph.describe(host)["menu"])
            assert host.registry.file("isf_glow") is None
            assert "isf_glow" in shader_folders.marks(shader_folders.root(tmp_path))["favourites"]   # marks stay
            with pytest.raises(shader_delete.DeleteError, match="not on disk"):
                host.delete_shaders(["isf_glow"])
            host.load_patch(saved)                                         # it carries the shader's text
            run(host, 1)
            assert not host.graph.instances["glow"].manifest.missing
            assert shader_value(host.read_output("glow")[0, 0, :3]) == pytest.approx(before, abs=0.01)
    finally:
        ctx.release()


def test_the_running_patch_goes_on_running_a_shader_deleted_under_it(tmp_path, trash):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Glow.fs", FLAT % "0.5")
    ctx = standalone_context(330)
    try:
        with Host((32, 18), ctx=ctx, module_dirs=[TEST_MODULES], folder=str(tmp_path)) as host:
            host.load_patch({"instances": [{"id": "glow", "module": "isf_glow"}], "wires": []})
            run(host, 1)
            before = shader_value(host.read_output("glow")[0, 0, :3])
            host.delete_shaders(["isf_glow"])
            assert trash.got == ["Glow.fs"]
            host.apply_edits([])                                           # rebuilt: still its text
            run(host, 1)
            assert not host.graph.instances["glow"].manifest.missing
            assert shader_value(host.read_output("glow")[0, 0, :3]) == pytest.approx(before, abs=0.01)
            assert "isf_glow" in host.patch()["shaders"]                   # and saved with it
    finally:
        ctx.release()


def test_the_app_says_what_would_go_with_used_by_and_refuses_with_the_reason(tmp_path):
    needs_gl()
    settings = tmp_path / "settings"
    where = shader_folders.folders(settings)
    write(where["ISF"] / "Glow" / "Glow.fs", FLAT % "0.5")
    write(settings / "patches" / "Show.json", json.dumps({"instances": [{"id": "g", "module": "isf_glow"}], "wires": []}))
    app = App(settings)
    try:
        r = app.post("/api/shader_delete", {"ids": ["isf_glow"], "dry": True})
        assert r["ok"] is True and r["goes"] == [str(where["ISF"] / "Glow")] and r["bin"] is True
        [used] = r["used"]
        assert used["id"] == "isf_glow" and "1 patch (Show)" in used["text"]
        assert "still open: they carry the shader" in used["warning"]
        assert (where["ISF"] / "Glow" / "Glow.fs").exists()
        refused = app.post("/api/shader_delete", {"ids": ["nope"]})
        assert refused["ok"] is False and "not on disk" in refused["error"]
        assert app.post("/api/shader_delete", {"ids": []})["ok"] is False
    finally:
        app.close()


# ---------------------------------------------------------------------------- the pane (page.html)
def test_the_pane_has_delete_with_one_confirmation_listing_what_goes():
    text = page_source.page_text()
    p = text[text.index("const shaderManagerPanel"):]
    p = p[:p.index("  return {update")]
    assert 'textContent: "Delete"' in p
    assert '"/api/shader_delete"' in p and "dry: true" in p
    assert "confirm(" in p and "recycle bin" in p
    assert "asked.bin === false" in p and "deletes for good" in p          # a drive with no bin says so


@pytest.mark.skipif(os.name != "nt", reason="only Windows has drives without a recycle bin to tell apart")
def test_a_network_share_has_no_recycle_bin(tmp_path):
    assert shader_delete.has_bin(tmp_path) is True
    assert shader_delete.has_bin(r"\\nas\share\Shaders\ISF\Glow.fs") is False
