"""The Shader manager pane (scoobiekw/MagicLumenSynth#472, lumensynth/shader_manager.py): what the
Shaders folder holds, listed by kind and folder from the registry's own scan, searched by name,
credit and category; the pane starts hidden and File > Shader manager… shows it."""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import layout  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_manager  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import Manifest  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
ISF = '/*{"CREDIT": "%s", "CATEGORIES": [%s], "DESCRIPTION": "A test", "INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(0.5); }\n'
PRESET = "[preset00]\nzoom=1.01\nper_frame_1=rot = 0.1*sin(time);\n"
TOY = {"info": {"name": "Toy", "username": "toymaker", "tags": ["wave", "noise"]},
       "renderpass": [{"name": "Image", "type": "image", "inputs": [], "outputs": [],
                       "code": "void mainImage(out vec4 c, in vec2 f) { c = vec4(1.0); }"}]}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def registry(settings):
    return Registry((TEST_MODULES,), shader_sources.shader_dirs(settings), shader_sources.find)


def filled(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Glitch" / "Tear.fs", ISF % ("Ana", '"Distortion", "Glitch"'))
    write(where["ISF"] / "Glow.fs", ISF % ("Bo", '"Light"'))
    write(where["Shadertoy"] / "Toy.json", json.dumps(TOY))
    write(where["MilkDrop"] / "Pack" / "Swirl.milk", PRESET)
    return where, shader_manager.entries(registry(tmp_path), where)


def test_it_lists_each_shader_under_its_kind_and_folder_in_the_panes_order(tmp_path):
    where, found = filled(tmp_path)
    assert [(e["kind"], e["folder"], e["name"]) for e in found] == [
        ("ISF", [], "Glow"), ("ISF", ["Glitch"], "Tear"), ("Shadertoy", [], "Toy"), ("MilkDrop", ["Pack"], "Swirl")]
    tear = found[1]
    assert tear["id"] == "isf_tear" and tear["credit"] == "Ana" and tear["categories"] == "Distortion, Glitch"
    assert tear["description"] == "A test" and not tear["added"]
    assert os.path.samefile(tear["file"], where["ISF"] / "Glitch" / "Tear.fs")
    assert found[2]["credit"].startswith("toymaker") and found[2]["categories"] == "wave, noise"
    assert all(e["kind"] in shader_folders.KINDS for e in found)          # the host's own modules aren't listed


def test_search_narrows_by_name_credit_and_category_every_word_ignoring_case(tmp_path):
    _, found = filled(tmp_path)
    names = lambda text: [e["name"] for e in shader_manager.search(found, text)]   # noqa: E731
    assert names("") == names("  ") == ["Glow", "Tear", "Toy", "Swirl"]
    assert names("glow") == ["Glow"]                                   # by name
    assert names("ANA") == ["Tear"]                                    # by credit
    assert names("noise") == ["Toy"]                                   # by category (a Shadertoy tag)
    assert names("glitch ana") == ["Tear"] and names("glitch bo") == []    # every word


def test_one_read_from_a_folder_added_by_hand_is_marked_added(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    write(elsewhere / "Far.fs", ISF % ("Cy", ""))
    reg = Registry((TEST_MODULES,), [elsewhere], shader_sources.find)
    [far] = shader_manager.entries(reg, shader_folders.folders(tmp_path / "settings"))
    assert far["name"] == "Far" and far["added"] and far["folder"] == []


def test_a_shader_a_patch_carries_is_listed_without_a_file(tmp_path):
    reg = registry(tmp_path)
    reg.add(shader_sources.load_isf(ISF % ("Di", ""), "Carried"))
    [carried] = shader_manager.entries(reg, shader_folders.folders(tmp_path))
    assert carried["id"] == "isf_carried" and carried["file"] is None and not carried["added"]


def test_thousands_are_listed_and_searched_quickly():
    reg = Registry((TEST_MODULES,))
    base = shader_sources.load_isf(ISF % ("Ed", '"Generator"'), "Base")
    for n in range(2000):
        reg.add(Manifest(f"isf_s{n}", "1.0.0", f"Shader {n}", base.inputs, base.outputs, base.parameters,
                         base.fragment, base.services, shader=base.shader, about=base.about))
    start = time.perf_counter()
    found = shader_manager.entries(reg)
    assert len(found) == 2000 and len(shader_manager.search(found, "shader 19")) == sum("19" in str(n) for n in range(2000))
    assert time.perf_counter() - start < 1.0


def test_the_pane_starts_hidden_and_file_shader_manager_shows_it():
    assert "shaders" in layout.FIXED and layout.PANE_NAMES["shaders"] == "Shader manager"
    start = layout.default(layout.panes_for([]))
    assert {"pane": "shaders", "window": "main", "near": "graph", "side": "right"} in start["hidden"]
    shown = layout.apply(start, {"op": "show", "pane": "shaders"}, layout.panes_for([]))
    assert "shaders" not in layout.hidden(shown)
    file = menu.build("main", {})["menus"][0]["items"]
    item = next(i for i in file if i.get("label") == "Shader manager…")
    assert item["action"] == "show_pane" and item["args"] == {"pane": "shaders", "show": True}


def test_the_page_adds_from_the_pane_and_takes_its_drop():
    page = open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8").read()
    assert "shaderManagerPanel.update(s)" in page and 'id: "shaders"' in page
    assert "window.graphAddModule" in page and "getData(MODULE_DRAG)" in page


def test_a_shader_in_another_kinds_folder_is_still_in_the_shaders_folder(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Toy.json", json.dumps(TOY))            # a Shadertoy export kept with the ISF shaders
    [toy] = shader_manager.entries(registry(tmp_path), where)
    assert toy["kind"] == "Shadertoy" and not toy["added"]


def test_the_registry_counts_its_changes_so_the_list_is_built_again_only_then(tmp_path):
    reg = registry(tmp_path)
    before = reg.revision
    assert reg.revision == before                                # nothing changed: the App's cache holds
    reg.add(shader_sources.load_isf(ISF % ("Fy", ""), "Added"))
    assert reg.revision > before
    after = reg.revision
    reg.rescan()
    assert reg.revision > after


def test_showing_a_pane_already_shown_brings_its_tab_forward():
    panes = layout.panes_for([])
    start = layout.apply(layout.default(panes), {"op": "show", "pane": "shaders"}, panes)
    tabbed = layout.apply(start, {"op": "tab", "pane": "shaders", "to": "graph"}, panes)
    behind = layout.apply(tabbed, {"op": "activate", "pane": "graph"}, panes)
    front = layout.apply(behind, {"op": "show", "pane": "shaders"}, panes)
    assert json.dumps(front).count('"active": "shaders"') == 1
