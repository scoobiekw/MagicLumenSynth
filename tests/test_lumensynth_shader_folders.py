"""The Shaders folder (docs/adr/0005, lumensynth/shader_folders.py): one folder per kind under the
settings folder, its subfolders nested submenus of the add menu's Shaders, the old layout moved
in, and File > Import shaders copying in from the usual other places."""
import json
import os
import sys
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")

from lumensynth import Host  # noqa: E402
from lumensynth import ffgl_sources  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_import  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
FLAT = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(%s); }\n'
PLUGIN = shader_folders.EXTENSIONS["FFGL"][0]      # .dll on Windows, .bundle elsewhere
PRESET = "[preset00]\nzoom=1.01\nper_frame_1=rot = 0.1*sin(time);\n"
TABS = json.dumps({"name": "Toy", "shadertoy_tabs": {"Image": "void mainImage(out vec4 c, in vec2 f) { c = vec4(1.0); }"}})


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder):
    return Host((32, 18), ctx=ctx, module_dirs=[TEST_MODULES], folder=str(folder))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def labels(items):
    return [i.get("label") for i in items if not i.get("separator")]


def submenu(items, *path):
    for label in path:
        items = next(i for i in items if i.get("label") == label)["items"]
    return items


# ---------------------------------------------------------------------------- the tree
def test_a_files_place_is_its_folders_less_one_named_after_it(tmp_path):
    root = tmp_path / "ISF"
    assert shader_folders.place(root / "Glow.fs", root) == ()
    assert shader_folders.place(root / "Glitch" / "Deep" / "Tear.fs", root) == ("Glitch", "Deep")
    assert shader_folders.place(root / "Packs" / "Logo" / "Logo.fs", root) == ("Packs",)     # its own folder
    assert shader_folders.place(root / "Logo.fs" / "Logo.fs", root) == ()                     # unzipped as it was
    assert shader_folders.place(tmp_path / "elsewhere" / "x.fs", root) == ()


def test_the_shaders_menu_nests_each_kinds_folders_folders_first():
    def entry(mid, name, kind, *folder):
        return {"id": mid, "name": name, "version": "1.0.0", "kind": kind, "folder": list(folder)}

    entries = [entry("isf_b", "B", "ISF"), entry("isf_a", "a", "ISF", "glitch"),
               entry("isf_c", "C", "ISF", "Glitch", "Deep"), entry("isf_d", "D", "ISF", "Colour"),
               entry("ffgl_x", "X", "FFGL", "Resolume Arena"),
               entry("milkdrop_y", "Y", "MilkDrop", "NestDrop", "Cream of the Crop")]
    menu = shader_folders.menu(entries, {"ISF": "I", "Shadertoy": "S", "FFGL": "F", "MilkDrop": "M"})
    assert labels(menu) == ["ISF", "Shadertoy", "FFGL", "MilkDrop", "Rescan the Shaders folder"]
    assert labels(submenu(menu, "ISF")) == ["Colour", "glitch", "B"]
    assert labels(submenu(menu, "ISF", "glitch")) == ["Deep", "a"]          # one folder, whatever its case
    assert submenu(menu, "ISF", "glitch", "Deep") == [{"label": "C", "title": "C (isf_c 1.0.0)", "module": "isf_c"}]
    assert submenu(menu, "FFGL", "Resolume Arena")[0]["module"] == "ffgl_x"
    [empty] = submenu(menu, "Shadertoy")
    assert empty["enabled"] is False and "S" in empty["title"]
    assert submenu(menu, "MilkDrop", "NestDrop", "Cream of the Crop")[0]["module"] == "milkdrop_y"
    assert all(i.get("enabled", True) for i in menu)                         # nothing greyed out: NestDrop is MilkDrop's


def test_the_add_menu_shows_shaders_by_kind_as_their_folders_nest_and_adds_from_deep_in(ctx, tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Glow.fs", FLAT % "0.5")
    write(where["ISF"] / "Glitch" / "Deep" / "Tear.fs", FLAT % "1.0")
    write(where["Shadertoy"] / "Toys" / "Toy.json", TABS)
    with make_host(ctx, tmp_path) as host:
        menu = node_graph.describe(host)["menu"]
        assert set(labels(menu)) <= {*node_graph.CATEGORIES, node_graph.LIBRARY_HEADING} and "Shaders" in labels(menu)
        shaders = submenu(menu, "Shaders")
        assert labels(submenu(shaders, "ISF")) == ["Glitch", "Glow"]
        assert [i["module"] for i in submenu(shaders, "ISF", "Glitch", "Deep")] == ["isf_tear"]
        assert [i["module"] for i in submenu(shaders, "Shadertoy", "Toys")] == ["shadertoy_toy"]
        assert all(i.get("module") not in ("isf_tear", "isf_glow") for g in menu if g["label"] != "Shaders"
                   for i in g["items"])
        host.load_patch({"instances": [], "wires": []})
        host.apply_edits([{"op": "add_instance", "instance": {"module": "isf_tear", "position": [10, 10]}}])
        [inst] = host.graph.instances.values()
        assert inst.manifest.id == "isf_tear"
        saved = json.loads(json.dumps(host.patch()))
    write(where["ISF"] / "Elsewhere" / "Tear.fs", (where["ISF"] / "Glitch" / "Deep" / "Tear.fs").read_text())
    (where["ISF"] / "Glitch" / "Deep" / "Tear.fs").unlink()
    with make_host(ctx, tmp_path) as host:                                  # moved: the same module
        host.load_patch(saved)
        assert [i.manifest.id for i in host.graph.instances.values()] == ["isf_tear"]
        shaders = submenu(node_graph.describe(host)["menu"], "Shaders")
        assert [i["module"] for i in submenu(shaders, "ISF", "Elsewhere")] == ["isf_tear"]


def test_a_shader_a_patch_carries_and_isnt_on_disk_is_offered_at_the_top_of_its_kind(ctx, tmp_path):
    other = tmp_path / "other"
    write(shader_folders.folders(other)["ISF"] / "Deep" / "Carried.fs", FLAT % "0.25")
    with make_host(ctx, other) as host:
        host.load_patch({"instances": [{"id": "c", "module": "isf_carried"}], "wires": []})
        saved = json.loads(json.dumps(host.patch()))
    with make_host(ctx, tmp_path / "here") as host:
        host.load_patch(saved)
        shaders = submenu(node_graph.describe(host)["menu"], "Shaders")
        assert [i.get("module") for i in submenu(shaders, "ISF")] == ["isf_carried"]


# ---------------------------------------------------------------------------- the old layout
def test_the_old_layout_is_moved_in(tmp_path):
    old = tmp_path / "Shaders"
    write(old / "Glow.fs", FLAT % "0.5")
    write(old / "Logo" / "Logo.fs", FLAT % "1.0")
    write(old / "Logo" / "red.png", "png")
    write(old / "Toy.json", TABS)
    write(old / "Loose.milk", PRESET)
    write(old / "NestDrop" / "Pack" / "Kept.milk", PRESET)      # once offered as a kind to come
    plugins = tmp_path / shader_import.OLD_PLUGINS
    write(plugins / "Pack" / ("Thing" + PLUGIN), "dll")
    picked = tmp_path / "far" / ("Picked" + PLUGIN)
    write(picked, "dll")
    cache = {str(plugins / "Pack" / ("Thing" + PLUGIN)): {"size": 3, "mtime": 1.0, "bad": "it stopped the host"},
             str(picked): {"size": 3, "mtime": 2.0, "info": {}}}
    (tmp_path / ffgl_sources.CACHE_FILE).write_text(json.dumps({"cache": cache, "picked": [str(picked)]}))
    shader_import.prepare(tmp_path)
    where = shader_folders.folders(tmp_path)
    assert (where["ISF"] / "Glow.fs").is_file() and (where["ISF"] / "Logo" / "red.png").is_file()
    assert (where["Shadertoy"] / "Toy.json").is_file()
    assert (where["FFGL"] / "Pack" / ("Thing" + PLUGIN)).is_file() and not plugins.exists()
    assert (where["FFGL"] / ("Picked" + PLUGIN)).is_file() and picked.is_file()          # copied, not moved
    assert (where["MilkDrop"] / "Loose.milk").is_file()
    assert (where["MilkDrop"] / "NestDrop" / "Pack" / "Kept.milk").is_file()
    assert sorted(p.name for p in old.iterdir()) == ["FFGL", "ISF", "MilkDrop", "Shadertoy"]
    kept = json.loads((tmp_path / ffgl_sources.CACHE_FILE).read_text())
    assert "picked" not in kept
    assert kept["cache"][str(where["FFGL"] / "Pack" / ("Thing" + PLUGIN))]["bad"]        # still marked bad
    assert str(where["FFGL"] / ("Picked" + PLUGIN)) in kept["cache"]
    shader_import.prepare(tmp_path)                                               # again: nothing to do
    assert (where["ISF"] / "Glow.fs").is_file()


def test_a_kinds_folder_in_another_case_is_that_kinds_folder(tmp_path):
    write(tmp_path / "Shaders" / "isf" / "Glow.fs", FLAT % "1.0")
    shader_folders_before = sorted(p.name for p in (tmp_path / "Shaders").iterdir())
    shader_import.prepare(tmp_path)
    shader_import.prepare(tmp_path)
    assert (tmp_path / "Shaders" / shader_folders_before[0] / "Glow.fs").is_file()       # not moved deeper


def test_a_name_taken_already_leaves_the_old_file_where_it_is(tmp_path):
    write(tmp_path / "Shaders" / "ISF" / "Glow.fs", FLAT % "1.0")
    write(tmp_path / "Shaders" / "Glow.fs", FLAT % "0.5")
    shader_import.prepare(tmp_path)
    assert (tmp_path / "Shaders" / "Glow.fs").is_file()
    assert "1.0" in (tmp_path / "Shaders" / "ISF" / "Glow.fs").read_text()


# ---------------------------------------------------------------------------- Import shaders
@pytest.fixture
def places(tmp_path, monkeypatch):
    isf, resolume, down = tmp_path / "ProgramData" / "ISF", tmp_path / "Resolume Arena", tmp_path / "Downloads"
    write(isf / "Stock" / "Blur.fs", FLAT % "0.1")
    write(isf / "Stock" / "notes.txt", "kept with them")
    write(resolume / ("Fx" + PLUGIN), "MZ ... plugMain ...")
    write(down / "Glow.fs", '/*{"INPUTS": [], "IMPORTED": {"l": {"PATH": "red.png"}}}*/\nvoid main() {}\n')
    write(down / "red.png", "png")
    write(down / "Glow.vs", "void main() {}")
    write(down / "bank.json", '{"statement": 1}')                           # not a shader
    write(down / "a" / "Toy.json", TABS)
    write(down / "a" / "b" / "c" / "d" / "Deep.fs", FLAT % "1.0")          # too deep
    write(down / ("other" + PLUGIN), "MZ nothing")                                 # not a plugin
    write(down / ("Fx2" + PLUGIN), "MZ plugMain")
    write(down / "Far.fs", '/*{"INPUTS": [], "IMPORTED": {"l": {"PATH": "%s"}}}*/\nvoid main() {}\n'
          % (tmp_path / "secret.png").as_posix())
    write(tmp_path / "secret.png", "not beside it")
    found = [("ISF", "ISF", isf, True), ("FFGL", "Resolume Arena", resolume, True),
             *((k, "Downloads", down, False) for k in shader_folders.KINDS)]
    monkeypatch.setattr(shader_import, "places", lambda: found)
    return found


def test_import_offers_the_usual_places_and_copies_in_those_picked(places, tmp_path):
    settings = tmp_path / "settings"
    offered = {(p["kind"], p["name"]): p for p in shader_import.scan(settings)}
    assert {k: sorted(p["files"]) for k, p in offered.items()} == {
        ("ISF", "ISF"): [os.path.join("Stock", "Blur.fs")], ("FFGL", "Resolume Arena"): ["Fx" + PLUGIN],
        ("ISF", "Downloads"): ["Far.fs", "Glow.fs"], ("Shadertoy", "Downloads"): [os.path.join("a", "Toy.json")],
        ("FFGL", "Downloads"): ["Fx2" + PLUGIN]}
    assert all(p["new"] == len(p["files"]) for p in offered.values())
    ids = {offered[("ISF", "ISF")]["id"], offered[("ISF", "Downloads")]["id"], offered[("Shadertoy", "Downloads")]["id"]}
    assert shader_import.bring_in(settings, ids) == 7                      # Far.fs, but not its far image
    where = shader_folders.folders(settings)
    assert (where["ISF"] / "ISF" / "Stock" / "notes.txt").is_file()        # a folder made for them: all of it
    assert sorted(p.name for p in (where["ISF"] / "Downloads").iterdir()) == ["Far.fs", "Glow.fs", "Glow.vs", "red.png"]
    assert (where["Shadertoy"] / "Downloads" / "a" / "Toy.json").is_file()
    assert not (where["FFGL"]).exists() or not any(where["FFGL"].iterdir())
    again = {(p["kind"], p["name"]): p["new"] for p in shader_import.scan(settings)}
    assert again[("ISF", "Downloads")] == 0 and again[("FFGL", "Downloads")] == 1
    assert shader_import.bring_in(settings, ids) == 0                      # in already: left as it is


def test_imported_shaders_are_offered_after_the_import(ctx, places, tmp_path):
    settings = tmp_path / "settings"
    with make_host(ctx, settings) as host:
        offered = {(p["kind"], p["name"]): p["id"] for p in host.import_shaders()}
        assert host.import_shaders([offered[("ISF", "ISF")]]) == {"copied": 2}
        shaders = submenu(node_graph.describe(host)["menu"], "Shaders")
        assert [i["module"] for i in submenu(shaders, "ISF", "ISF", "Stock")] == ["isf_blur"]


def make_zip(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)


def test_zips_in_downloads_are_looked_into_after_a_reality_check(tmp_path, monkeypatch):
    down = tmp_path / "Downloads"
    logo = '/*{"INPUTS": [], "IMPORTED": {"l": {"PATH": "img/red.png"}}}*/\nvoid main() {}\n'
    make_zip(down / "Pack.zip", {"Pack/Logo.fs": logo, "Pack/Logo.vs": "void main() {}", "Pack/img/red.png": "png",
                                 "Pack/readme.txt": "hi", "__MACOSX/Pack/._Logo.fs": logo, "../Evil.fs": FLAT % "1.0",
                                 "Toys/Toy.json": TABS, "Fx" + PLUGIN: "MZ plugMain"})
    make_zip(down / "Bomb.zip", {"Bomb.fs": FLAT % "1.0" + " " * (4 << 20)})          # packs far too small
    make_zip(down / "Huge.zip", {"Huge.fs": FLAT % "1.0"})
    (down / "Broken.zip").write_bytes(b"PK not really")
    found = [(k, "Downloads", down, False) for k in shader_folders.KINDS]
    monkeypatch.setattr(shader_import, "places", lambda: found)
    monkeypatch.setattr(shader_import, "ZIP_LARGEST", max((down / "Pack.zip").stat().st_size,
                                                          (down / "Bomb.zip").stat().st_size) + 1)
    with open(down / "Huge.zip", "ab") as f:                                         # bigger than ZIP_LARGEST
        f.write(b"\0" * shader_import.ZIP_LARGEST)
    settings = tmp_path / "settings"
    offered = {p["kind"]: p for p in shader_import.scan(settings)}
    assert offered["ISF"]["files"] == [os.path.join("Pack", "Pack", "Logo.fs")]
    assert offered["Shadertoy"]["files"] == [os.path.join("Pack", "Toys", "Toy.json")]
    assert offered["FFGL"]["files"] == [os.path.join("Pack", "Fx" + PLUGIN)]
    assert shader_import.bring_in(settings, {offered["ISF"]["id"], offered["Shadertoy"]["id"]}) == 4
    isf = shader_folders.folders(settings)["ISF"] / "Downloads" / "Pack" / "Pack"
    assert sorted(str(p.relative_to(isf)) for p in isf.rglob("*") if p.is_file()) == [
        "Logo.fs", "Logo.vs", os.path.join("img", "red.png")]
    assert (isf / "Logo.fs").read_text() == logo
    assert not list(settings.rglob("Evil.fs"))


def test_import_wont_look_in_the_shaders_folder_or_one_holding_it(ctx, places, tmp_path):
    """scoobiekw/MagicLumenSynth#263: its copies would be found again by the next look."""
    settings = tmp_path / "settings"
    with make_host(ctx, settings) as host:
        for inside in (settings / "Shaders" / "ISF", settings / "Shaders", settings):
            inside.mkdir(parents=True, exist_ok=True)
            with pytest.raises(ValueError, match="where the shaders are kept"):
                host.import_folder(str(inside))
        assert host.import_folders() == []
