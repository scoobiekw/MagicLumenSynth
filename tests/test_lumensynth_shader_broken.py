"""The Shader manager's Broken filter (scoobiekw/MagicLumenSynth#475, lumensynth/shader_manager.py
broken): files that don't parse, shaders that don't compile, plugins that failed to load or are
marked bad (with Try again), and Shadowed files naming the one offered, each with why; the
filter shows its count."""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from lumensynth import ffgl_sources  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_manager  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.shader_thumbs import ShaderThumbs  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
ISF = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(%s, 0.25, 0.5, 1.0); }\n'
GLSL_ERROR = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(oops); }\n'
UNPARSABLE = '/*{"INPUTS": [}*/\nvoid main() { gl_FragColor = vec4(1.0); }\n'
BAD = "the host stopped while loading or starting it last time"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def bad_plugin(settings):
    """A plugin file in the Shaders folder's FFGL that ffgl.json marks bad (as _crashed marks one)."""
    path = shader_folders.folders(settings)["FFGL"] / ("Crasher" + ffgl_sources.EXTENSIONS[0])
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".bundle":
        path.mkdir()
    else:
        path.write_bytes(b"not loaded: marked bad")
    st = os.stat(path)
    cache = {str(path): {"size": st.st_size, "mtime": st.st_mtime, "bad": BAD}}
    write(settings / ffgl_sources.CACHE_FILE, json.dumps({"cache": cache}))
    return path


def filled(settings):
    """The issue's test Shaders folder: an unparsable .fs, an ISF shader with a GLSL error, a plugin
    marked bad, and two ISF files of the same name."""
    where = shader_folders.folders(settings)
    files = {"unparsable": write(where["ISF"] / "Garbled.fs", UNPARSABLE),
             "error": write(where["ISF"] / "Broken.fs", GLSL_ERROR),
             "first": write(where["ISF"] / "A" / "Twin.fs", ISF % "0.1"),
             "second": write(where["ISF"] / "B" / "Twin.fs", ISF % "0.9"),
             "fine": write(where["ISF"] / "Fine.fs", ISF % "0.5"),
             "plugin": bad_plugin(settings)}
    return where, files


def by_what(items):
    return {w: [i for i in items if i["what"] == w] for w in shader_manager.BROKEN}


# ------------------------------------------------------------------------------- the scan
def test_the_scan_reports_the_files_it_passes_over(tmp_path):
    write(tmp_path / "ISF" / "Garbled.fs", UNPARSABLE)
    write(tmp_path / "ISF" / "Good.fs", ISF % "0.5")
    write(tmp_path / "MilkDrop" / "Huge.milk", "x" * 3_000_000)       # too big for a preset
    passed = []
    found = shader_sources.find([tmp_path / "ISF", tmp_path / "MilkDrop"], passed)
    assert [m.id for m in found] == ["isf_good"]
    why = {os.path.basename(p["file"]): p["why"] for p in passed}
    assert set(why) == {"Garbled.fs", "Huge.milk"}
    assert "no JSON header" in why["Garbled.fs"] and "too big" in why["Huge.milk"]
    assert [m.id for m in shader_sources.find([tmp_path / "ISF"])] == ["isf_good"]    # as before, without a list


def test_the_registry_keeps_what_its_last_scan_passed_over_and_shadowed(tmp_path):
    where, files = filled(tmp_path)
    reg = Registry((TEST_MODULES,), shader_sources.shader_dirs(tmp_path), shader_sources.find)
    assert [os.path.basename(p["file"]) for p in reg.passed_over] == ["Garbled.fs"]
    [twin] = reg.shadowed
    assert twin == {"id": "isf_twin", "file": str(files["second"]), "by": str(files["first"])}
    assert reg.file("isf_twin") == str(files["first"])                 # the first found is the one offered
    files["second"].unlink()
    reg.rescan()
    assert reg.shadowed == [] and len(reg.passed_over) == 1           # the last scan's, not every one's


# ------------------------------------------------------------------------------- the list
def test_the_broken_list_has_all_four_each_with_its_reason(tmp_path):
    settings = tmp_path / "settings"
    where, files = filled(settings)
    reg = Registry((TEST_MODULES,), shader_sources.shader_dirs(settings), shader_sources.find)
    found = shader_manager.entries(reg, where)
    plugins = ffgl_sources.Plugins(settings)
    plugins.modules()                                                 # the scan: the marked one is skipped
    errors = {"isf_broken": "the shader didn't compile: 'oops' : undeclared identifier"}
    items = shader_manager.broken(reg, plugins.found, errors, found)
    got = by_what(items)
    assert [i["what"] for i in items] == list(shader_manager.BROKEN)  # one of each, in that order
    [unread], [compiled], [plugin], [shadowed] = got.values()
    assert unread["name"] == "Garbled" and unread["kind"] == "ISF" and "no JSON header" in unread["why"]
    assert compiled["id"] == "isf_broken" and "undeclared identifier" in compiled["why"]
    assert compiled["file"] == str(files["error"])
    assert plugin["kind"] == "FFGL" and plugin["why"] == f"marked bad: {BAD}" and plugin["retry"] == str(files["plugin"])
    assert shadowed["file"] == str(files["second"]) and shadowed["by"] == str(files["first"])
    assert shadowed["kind"] == "ISF" and "Twin.fs has its module id (isf_twin)" in shadowed["why"]
    assert all(i["retry"] is None for i in items if i["what"] != "plugin")
    assert json.dumps(items)                                          # as the page gets it
    assert [i["what"] for i in shader_manager.search_broken(items, "twin")] == ["shadowed"]
    assert [i["what"] for i in shader_manager.search_broken(items, "MARKED bad")] == ["plugin"]


def test_compile_errors_come_from_the_thumbnails_cache(tmp_path):
    shader = write(tmp_path / "Broken.fs", GLSL_ERROR)
    fine = write(tmp_path / "Fine.fs", ISF % "0.5")
    thumbs = ShaderThumbs(tmp_path / "settings")
    entries = [{"id": "isf_broken", "kind": "ISF", "file": str(shader)}, {"id": "isf_fine", "kind": "ISF", "file": str(fine)},
               {"id": "isf_carried", "kind": "ISF", "file": None}]
    keys = thumbs.keys(entries)
    assert set(keys) == {"isf_broken", "isf_fine"}                    # not one carried by a patch
    assert thumbs.errors(keys) == {}                                  # nothing rendered yet
    thumbs.cache.put_error(keys["isf_broken"], "it didn't compile")
    assert thumbs.cache.errors() == {keys["isf_broken"]}
    again = ShaderThumbs(tmp_path / "settings")
    assert again.errors(again.keys(entries)) == {"isf_broken": "it didn't compile"}   # kept: the next run too


# ------------------------------------------------------------------------------- the app
def test_the_app_lists_all_four_counts_them_and_try_again_clears_the_mark(tmp_path):
    needs_gl()
    settings = tmp_path / "settings"
    where, files = filled(settings)
    app = App(settings)
    try:
        app.post("/api/patch/new", {})                                # no Output on air
        deadline = time.monotonic() + 30
        while not app.post("/api/shader_thumbs", {"ids": ["isf_broken"]})["thumbs"]["isf_broken"] and time.monotonic() < deadline:
            time.sleep(0.1)                                           # the compile check, as the rows are shown
        listed = app.json("/api/shaders")
        assert listed["broken"] == 4 and "broken_items" not in listed     # the count, on every list
        items = app.json("/api/shaders?broken=1")["broken_items"]
        got = by_what(items)
        assert [i["what"] for i in items] == list(shader_manager.BROKEN)
        assert "no JSON header" in got["unread"][0]["why"]
        assert got["compile"][0]["id"] == "isf_broken" and "didn't compile" in got["compile"][0]["why"]
        assert got["plugin"][0]["why"] == f"marked bad: {BAD}"
        assert os.path.samefile(got["shadowed"][0]["by"], files["first"])
        assert [i["what"] for i in app.json("/api/shaders?broken=1&q=garbled")["broken_items"]] == ["unread"]

        answer = app.post("/api/ffgl", {"action": "retry", "path": got["plugin"][0]["retry"]})
        assert answer["ok"] is True
        cache = json.loads((settings / ffgl_sources.CACHE_FILE).read_text(encoding="utf-8"))["cache"]
        assert all("bad" not in entry for entry in cache.values())    # the mark is gone
        [plugin] = by_what(app.json("/api/shaders?broken=1")["broken_items"])["plugin"]
        assert plugin["why"].startswith("it didn't load: ")           # loaded again by the rescan: not a plugin
    finally:
        app.close()


# ------------------------------------------------------------------------------- the pane
def test_the_pane_offers_broken_with_its_count_and_try_again():
    text = page_source.page_text()
    pane = text[text.index("const shaderManagerPanel"):]
    assert '"&broken=1"' in pane and "` Broken (${r.broken || 0})`" in pane
    assert 'api("/api/ffgl", {action: "retry", path})' in pane and '"Try again"' in pane
    assert '"Offered instead"' in pane and "Doesn't parse" in pane and "Shadowed" in pane


def test_a_second_plugin_file_of_the_same_id_is_shadowed_naming_the_one_loaded(tmp_path):
    reg = Registry((TEST_MODULES,))
    found = [{"path": "C:/FFGL/A/Glow.dll", "name": "Glow", "module": "ffgl_glow", "error": None, "bad": False},
             {"path": "C:/FFGL/B/Glow.dll", "name": "Glow", "module": None, "bad": False, "by": "C:/FFGL/A/Glow.dll",
              "error": "another plugin file has its id (ffgl_glow 1.0.0)"}]
    [item] = shader_manager.broken(reg, found, {}, [])
    assert item["what"] == "shadowed" and item["kind"] == "FFGL" and item["file"] == "C:/FFGL/B/Glow.dll"
    assert item["by"] == "C:/FFGL/A/Glow.dll" and item["retry"] is None and "Glow.dll has its module id" in item["why"]
