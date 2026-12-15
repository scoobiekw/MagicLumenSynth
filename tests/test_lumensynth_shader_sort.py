"""Sort into folders (scoobiekw/MagicLumenSynth#478, design: #267, docs/adr/0012): the Shader
manager moves shaders between the folders of their own kind (the add menu's submenus), each with
its companions, and makes, renames and removes (empty) folders. A plugin's FFGL cache entry moves
with it. Shaders are never renamed: a module's id comes from its name."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")

from PIL import Image  # noqa: E402

from lumensynth import Host  # noqa: E402
from lumensynth import ffgl  # noqa: E402
from lumensynth import ffgl_sources  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_sort  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_shaders import run  # noqa: E402
from test_lumensynth_shaders import shader_value  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
FLAT = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(%s); }\n'
LOGO = ('/*{"INPUTS": [], "IMPORTED": {"logo": {"PATH": "%s"}}}*/\n'
        "void main() { gl_FragColor = IMG_NORM_PIXEL(logo, vec2(0.5)); }\n")
PLUGIN = ffgl_sources.EXTENSIONS[0]


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def png(path, colour):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (2, 2), colour).save(path)


def registry(settings):
    return Registry((TEST_MODULES,), shader_sources.shader_dirs(settings), shader_sources.find)


def submenu(items, *path):
    for label in path:
        items = next(i for i in items if i.get("label") == label)["items"]
    return items


def rel(where, paths):
    return sorted(str(p.relative_to(where)).replace("\\", "/") for p in paths)


def files(folder):
    return rel(folder, (p for p in folder.rglob("*") if p.is_file()))


# ---------------------------------------------------------------------------- moving shaders
def test_an_isf_shader_moves_with_its_vertex_shader_and_images_into_a_new_folder(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Logo.fs", LOGO % "img/red.png")
    write(where["ISF"] / "logo.VS", "void main() { isf_vertShaderInit(); }\n")
    png(where["ISF"] / "img" / "red.png", (255, 0, 0))
    write(where["ISF"] / "Glow.fs", FLAT % "0.5")
    shader_sort.new_folder(tmp_path, "ISF", ["Logos"])
    out = shader_sort.move(tmp_path, [where["ISF"] / "Logo.fs"], "ISF", ["Logos"])
    assert files(where["ISF"]) == ["Glow.fs", "Logos/Logo.fs", "Logos/img/red.png", "Logos/logo.VS"]
    assert not (where["ISF"] / "img").exists()                             # the images' folder it left empty
    assert out["moved"][str(where["ISF"] / "Logo.fs")] == str(where["ISF"] / "Logos" / "Logo.fs")
    reg = registry(tmp_path)
    assert reg.folder("isf_logo") == ("Logos",) and reg.file("isf_logo") == str(where["ISF"] / "Logos" / "Logo.fs")
    assert reg.get("isf_logo").shader.source["vertex"]                     # its .vs still read
    offered = [{"id": m, "name": reg.get(m).name, "version": reg.get(m).version, "kind": "ISF",
                "folder": list(reg.folder(m))} for m in ("isf_logo", "isf_glow")]
    menu = shader_folders.menu(offered, where)
    assert [i["module"] for i in submenu(menu, "ISF", "Logos")] == ["isf_logo"]


def test_a_shader_in_a_folder_named_after_it_moves_with_the_whole_folder(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Pack" / "Logo" / "Logo.fs", LOGO % "red.png")
    png(where["ISF"] / "Pack" / "Logo" / "red.png", (255, 0, 0))
    write(where["ISF"] / "Pack" / "Logo" / "readme.txt", "hi")
    shader_sort.move(tmp_path, [where["ISF"] / "Pack" / "Logo" / "Logo.fs"], "ISF", ["Other"])
    assert files(where["ISF"]) == ["Other/Logo/Logo.fs", "Other/Logo/readme.txt", "Other/Logo/red.png"]
    assert registry(tmp_path).folder("isf_logo") == ("Other",)
    assert (where["ISF"] / "Pack").is_dir()                                # the folder it left stays (an empty submenu)


def test_a_shader_picked_with_the_one_whose_folder_it_sits_in_goes_with_that_folder(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Blur" / "Blur.fs", FLAT % "0.1")
    write(where["ISF"] / "Blur" / "Extra.fs", FLAT % "0.2")
    for order in ([0, 1], [1, 0]):
        paths = [where["ISF"] / "Blur" / "Blur.fs", where["ISF"] / "Blur" / "Extra.fs"]
        out = shader_sort.move(tmp_path, [paths[n] for n in order], "ISF", ["Into"])
        assert files(where["ISF"]) == ["Into/Blur/Blur.fs", "Into/Blur/Extra.fs"] and out["moved"]
        shutil.move(str(where["ISF"] / "Into" / "Blur"), str(where["ISF"] / "Blur"))


def test_an_image_another_shader_still_reads_is_copied_not_moved(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "A.fs", LOGO % "red.png")
    write(where["ISF"] / "B.fs", LOGO % "red.png")
    png(where["ISF"] / "red.png", (255, 0, 0))
    shader_sort.move(tmp_path, [where["ISF"] / "A.fs"], "ISF", ["Moved"])
    assert files(where["ISF"]) == ["B.fs", "Moved/A.fs", "Moved/red.png", "red.png"]
    shader_sort.move(tmp_path, [where["ISF"] / "B.fs"], "ISF", ["Both"])
    shader_sort.move(tmp_path, [where["ISF"] / "Moved" / "A.fs"], "ISF", ["Both"])   # the same image there: kept
    assert files(where["ISF"]) == ["Both/A.fs", "Both/B.fs", "Both/red.png"]


def test_several_move_at_once_and_a_clash_moves_none(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "A.fs", FLAT % "0.1")
    write(where["ISF"] / "Sub" / "B.fs", FLAT % "0.2")
    write(where["ISF"] / "Into" / "B.fs", FLAT % "0.3")
    with pytest.raises(shader_sort.SortError, match="B.fs"):
        shader_sort.move(tmp_path, [where["ISF"] / "A.fs", where["ISF"] / "Sub" / "B.fs"], "ISF", ["Into"])
    assert files(where["ISF"]) == ["A.fs", "Into/B.fs", "Sub/B.fs"]            # nothing moved
    (where["ISF"] / "Into" / "B.fs").unlink()
    out = shader_sort.move(tmp_path, [where["ISF"] / "A.fs", where["ISF"] / "Sub" / "B.fs"], "ISF", ["Into"])
    assert files(where["ISF"]) == ["Into/A.fs", "Into/B.fs"] and len(out["moved"]) == 2


def test_a_shader_moves_only_within_its_kinds_folder_and_never_from_outside_the_shaders_folder(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "A.fs", FLAT % "0.1")
    write(tmp_path / "Elsewhere" / "C.fs", FLAT % "0.1")
    with pytest.raises(shader_sort.SortError, match="ISF"):
        shader_sort.move(tmp_path, [where["ISF"] / "A.fs"], "Shadertoy", ["X"])
    with pytest.raises(shader_sort.SortError, match="outside the Shaders folder"):
        shader_sort.move(tmp_path, [tmp_path / "Elsewhere" / "C.fs"], "ISF", ["X"])
    for bad in (["..", "X"], ["a/b"], [""], ["con"], ["x:"], []):
        with pytest.raises(shader_sort.SortError):
            shader_sort.move(tmp_path, [where["ISF"] / "A.fs"], "ISF", bad) if bad else shader_sort.new_folder(tmp_path, "ISF", bad)
    assert files(where["ISF"]) == ["A.fs"] and (tmp_path / "Elsewhere" / "C.fs").is_file()


def test_moving_to_where_it_is_does_nothing(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Sub" / "A.fs", FLAT % "0.1")
    assert shader_sort.move(tmp_path, [where["ISF"] / "Sub" / "A.fs"], "ISF", ["Sub"]) == {"moved": {}}
    assert files(where["ISF"]) == ["Sub/A.fs"]


# ---------------------------------------------------------------------------- plugins
def fake_plugin(path):
    """A plugin file (a .bundle is a folder) the stubbed loader reads."""
    if PLUGIN == ".bundle":
        (path / "Contents").mkdir(parents=True)
        (path / "Contents" / "x").write_bytes(b"plugMain")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"MZ plugMain")


def info(path):
    return ffgl.PluginInfo(str(path), "GLOW", "Glow", "source", (2, 1), (1, 0), params=())


def test_a_moved_plugin_keeps_its_cache_entry_so_the_rescan_doesnt_load_it(tmp_path):
    folder = tmp_path / "settings"
    where = shader_folders.folders(folder)
    fake_plugin(where["FFGL"] / f"Glow{PLUGIN}")
    loaded = []
    plugins = ffgl_sources.Plugins(folder, reader=lambda p: loaded.append(p) or info(p))
    assert [m.folder for m in plugins.modules()] == [()] and len(loaded) == 1
    out = shader_sort.move(folder, [where["FFGL"] / f"Glow{PLUGIN}"], "FFGL", ["Lights"])
    plugins.moved(out["moved"])
    again = ffgl_sources.Plugins(folder, reader=lambda p: pytest.fail(f"loaded {p} again"))
    assert [(m.id, m.folder) for m in again.modules()] == [("ffgl_glow", ("Lights",))]
    assert str(where["FFGL"] / "Lights" / f"Glow{PLUGIN}") in json.loads((folder / ffgl_sources.CACHE_FILE).read_text())["cache"]


def test_a_plugin_marked_bad_stays_bad_when_moved(tmp_path):
    folder = tmp_path / "settings"
    where = shader_folders.folders(folder)
    dll = where["FFGL"] / "Pack" / f"Crash{PLUGIN}"
    fake_plugin(dll)
    where["FFGL"].mkdir(parents=True, exist_ok=True)
    (folder / ffgl_sources.LOADING_FILE).write_text(str(dll), encoding="utf-8")     # a host that died loading it
    plugins = ffgl_sources.Plugins(folder, reader=lambda p: pytest.fail("loaded a bad plugin"))
    assert plugins.modules() == [] and plugins.found[0]["bad"]
    plugins.moved(shader_sort.move(folder, [dll], "FFGL", [])["moved"])
    again = ffgl_sources.Plugins(folder, reader=lambda p: pytest.fail("loaded a bad plugin"))
    assert again.modules() == []
    [entry] = again.found
    assert entry["bad"] and entry["path"] == str(where["FFGL"] / f"Crash{PLUGIN}")


def test_a_loaded_plugin_isnt_moved_nor_its_folder_renamed(tmp_path):
    folder = tmp_path / "settings"
    where = shader_folders.folders(folder)
    dll = where["FFGL"] / "Pack" / f"Glow{PLUGIN}"
    fake_plugin(dll)
    loaded = lambda p: os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(dll))   # noqa: E731
    with pytest.raises(shader_sort.SortError, match="loaded"):
        shader_sort.move(folder, [dll], "FFGL", ["Other"], loaded=loaded)
    with pytest.raises(shader_sort.SortError, match="loaded"):
        shader_sort.rename_folder(folder, "FFGL", ["Pack"], "Renamed", loaded=loaded)
    assert dll.exists()


# ---------------------------------------------------------------------------- folders
def test_new_rename_and_remove_folder(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Glitch" / "Tear.fs", FLAT % "1.0")
    write(where["ISF"] / "Logo" / "Logo.fs", FLAT % "1.0")                 # a shader's own folder: not a submenu
    png(where["MilkDrop"] / "textures" / "a.png", (0, 0, 0))               # images only: not a submenu
    write(where["MilkDrop"] / "Pack" / "Swirl.milk", "[preset00]\nzoom=1\n")
    shader_sort.new_folder(tmp_path, "ISF", ["Empty", "Deeper"])
    with pytest.raises(shader_sort.SortError, match="already"):
        shader_sort.new_folder(tmp_path, "ISF", ["Glitch"])
    assert shader_sort.folders(tmp_path) == {"ISF": [["Empty"], ["Empty", "Deeper"], ["Glitch"]], "Shadertoy": [],
                                             "FFGL": [], "MilkDrop": [["Pack"]]}
    out = shader_sort.rename_folder(tmp_path, "ISF", ["Glitch"], "Broken")
    assert out["moved"][str(where["ISF"] / "Glitch" / "Tear.fs")] == str(where["ISF"] / "Broken" / "Tear.fs")
    assert registry(tmp_path).folder("isf_tear") == ("Broken",)
    shader_sort.rename_folder(tmp_path, "ISF", ["Broken"], "broken")       # only its case
    assert registry(tmp_path).folder("isf_tear") == ("broken",)
    with pytest.raises(shader_sort.SortError, match="isn't empty"):
        shader_sort.remove_folder(tmp_path, "ISF", ["broken"])
    with pytest.raises(shader_sort.SortError):
        shader_sort.rename_folder(tmp_path, "ISF", ["Logo"], "Other")      # renaming it would rename the shader's folder
    with pytest.raises(shader_sort.SortError):
        shader_sort.rename_folder(tmp_path, "ISF", ["Empty"], "broken")    # taken
    with pytest.raises(shader_sort.SortError, match="own folder|not a submenu"):
        shader_sort.rename_folder(tmp_path, "ISF", ["broken"], "Tear")     # it would be Tear's own, not a submenu
    with pytest.raises(shader_sort.SortError, match="own folder|not a submenu"):
        shader_sort.move(tmp_path, [where["ISF"] / "broken" / "Tear.fs"], "ISF", ["Empty", "tear"])
    (where["ISF"] / "Empty" / "Deeper" / "Thumbs.db").write_bytes(b"x")     # the system's: still empty
    assert ["Empty", "Deeper"] in shader_sort.folders(tmp_path)["ISF"]
    with pytest.raises(shader_sort.SortError):
        shader_sort.new_folder(tmp_path, "ISF", [".old"])                  # it wouldn't be listed
    shader_sort.remove_folder(tmp_path, "ISF", ["Empty"])                  # empty folders inside it go too
    assert not (where["ISF"] / "Empty").exists()
    with pytest.raises(shader_sort.SortError):
        shader_sort.remove_folder(tmp_path, "ISF", [])                     # the kind's own folder
    assert registry(tmp_path).folder("isf_tear") == ("broken",)


# ---------------------------------------------------------------------------- the host
def test_the_host_moves_rescans_and_the_add_menu_follows(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Logo.fs", LOGO % "red.png")
    png(where["ISF"] / "red.png", (255, 0, 0))
    ctx = standalone_context(330)
    try:
        with Host((32, 18), ctx=ctx, module_dirs=[TEST_MODULES], folder=str(tmp_path)) as host:
            host.load_patch({"instances": [{"id": "logo", "module": "isf_logo"}], "wires": []})
            host.shader_folder("new", "ISF", ["Logos"])
            host.move_shaders(["isf_logo"], "ISF", ["Logos"])
            assert [i["module"] for i in submenu(node_graph.describe(host)["menu"], "Shaders", "ISF", "Logos")] == ["isf_logo"]
            assert not (where["ISF"] / "red.png").exists()
            host.apply_edits([{"op": "add_instance", "instance": {"id": "again", "module": "isf_logo", "position": [0, 0]}}])
            run(host, 1)
            for i in ("logo", "again"):                                    # its image still read, where it is now
                assert shader_value(host.read_output(i)[0, 0, :3]) == pytest.approx([1, 0, 0], abs=0.01)
            with pytest.raises(shader_sort.SortError, match="not on disk|no file"):
                host.move_shaders(["nope"], "ISF", ["Logos"])
            host.shader_folder("rename", "ISF", ["Logos"], "Marks")
            assert registry(tmp_path).folder("isf_logo") == ("Marks",)
            assert host.registry.folder("isf_logo") == ("Marks",)
    finally:
        ctx.release()


def test_the_app_sorts_and_lists_the_folders_empty_ones_too(tmp_path):
    needs_gl()
    settings = tmp_path / "settings"
    where = shader_folders.folders(settings)
    write(where["ISF"] / "Glow.fs", FLAT % "0.5")
    write(where["ISF"] / "Tear.fs", FLAT % "1.0")
    app = App(settings)
    try:
        assert app.post("/api/shader_sort", {"op": "new", "kind": "ISF", "folder": ["Light"]})["ok"] is True
        assert app.json("/api/shaders")["folders"]["ISF"] == [["Light"]]
        assert app.post("/api/shader_sort", {"op": "move", "ids": ["isf_glow", "isf_tear"], "kind": "ISF",
                                             "to": ["Light"]})["ok"] is True
        listed = app.json("/api/shaders")["shaders"]
        assert [(e["id"], e["folder"]) for e in listed] == [("isf_glow", ["Light"]), ("isf_tear", ["Light"])]
        menu = app.json("/api/state")["graph"]["menu"]
        assert [i["module"] for i in submenu(menu, "Shaders", "ISF", "Light")] == ["isf_glow", "isf_tear"]
        refused = app.post("/api/shader_sort", {"op": "remove", "kind": "ISF", "folder": ["Light"]})
        assert refused["ok"] is False and "isn't empty" in refused["error"]
        assert app.post("/api/shader_sort", {"op": "rename", "kind": "ISF", "folder": ["Light"], "name": "Lights"})["ok"] is True
        assert submenu(app.json("/api/state")["graph"]["menu"], "Shaders", "ISF", "Lights")
        assert app.post("/api/shader_sort", {"op": "move", "ids": ["isf_glow"], "kind": "Shadertoy", "to": []})["ok"] is False
        assert app.post("/api/shader_sort", {"op": "rename_shader", "kind": "ISF", "folder": []})["ok"] is False
    finally:
        app.close()


# ---------------------------------------------------------------------------- the pane (page.html)
def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


def pane():
    text = page()
    out = text[text.index("const shaderManagerPanel"):]
    return out[:out.index("  return {update};")]


def test_the_pane_moves_by_dragging_or_move_to_and_has_the_folder_buttons():
    p = pane()
    assert 'api("/api/shader_sort"' in p
    for op in ('"move"', '"new"', '"rename"', '"remove"'):
        assert f"op: {op}" in p
    assert "Move to…" in p and "New folder" in p and "Rename folder" in p and "Remove folder" in p
    assert "SHADER_ROWS" in p                                              # rows dragged onto a folder's heading


def test_there_is_no_way_in_the_ui_to_rename_a_shader():
    p = pane()
    assert "Rename shader" not in p and "rename_shader" not in p
    assert 'op: "rename"' in p and "folder:" in p                         # the only rename is a folder's


def test_the_pages_script_parses(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to check the page's script")
    script = tmp_path / "page.js"
    script.write_text("\n;\n".join(re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", page(), re.S)), encoding="utf-8")
    done = subprocess.run([node, "--check", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
