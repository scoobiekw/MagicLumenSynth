"""File > Paste Shadertoy shader (scoobiekw/MagicLumenSynth#404): Add compiles the pasted code
first; a paste that doesn't compile is kept nowhere and comes back with each error at the pasted
tab's own line, so the dialog can stay open with the code. The name typed is the add menu's, the
box's and the dialog's. A pasted shader's box has Edit code, which reads its code back for the same
dialog; saving it replaces the shader and its boxes run the new code.

The compiler logs are parsed on samples of each driver's form; the real compiler runs through the
Host and through the app (the GL tests skip without an OpenGL 3.3 context)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import edits  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_shaders import make_host  # noqa: E402

PAGE = os.path.join(ROOT, "lumensynth", "page.html")

COMMON = "float twice(float x)\n{\n    return 2.0 * x;\n}\n"
GOOD = "void mainImage(out vec4 c, in vec2 f)\n{\n    c = vec4(twice(0.25));\n}\n"
BROKEN = "void mainImage(out vec4 c, in vec2 f)\n{\n    c = vec4(1.0);\n    c.r = nope;\n}\n"     # line 4
BROKEN_COMMON = "float twice(float x)\n{\n    return 2.0 * gone;\n}\n"                          # line 3


def fragment_line(tabs, tab, line):
    """The line of `tab`'s fragment shader (as the host wraps it) that its pasted `line` is."""
    head = shader_sources.SHADERTOY_HEAD.count("\n")
    common = tabs.get("Common", "").count("\n") + 1
    return head + (line if tab == "Common" else common + line)


# --- Reading a compiler's log (no GL)

@pytest.mark.parametrize("form", ["0({n}) : error C1503: undefined variable \"nope\"",      # NVIDIA
                                  "0:{n}(9): error: `nope' undeclared",                       # Mesa
                                  "ERROR: 0:{n}: 'nope' : undeclared identifier"])            # AMD, Intel
def test_each_drivers_error_is_at_the_pasted_tabs_own_line(form):
    tabs = {"Common": COMMON, "Image": BROKEN}
    log = "GLSL Compiler failed\n\nfragment_shader\n===============\n" + form.format(n=fragment_line(tabs, "Image", 4)) + "\n"
    [e] = shader_sources.pasted_errors(tabs, [("lumen_image", log)])
    assert (e["tab"], e["line"]) == ("Image", 4) and "nope" in e["text"] and "GLSL" not in e["text"]


def test_errors_are_one_each_and_common_ones_once_and_a_log_without_lines_is_kept_whole():
    tabs = {"Common": BROKEN_COMMON, "Buffer A": GOOD, "Image": BROKEN}
    common = fragment_line(tabs, "Common", 3)
    logs = [("Buffer A", f"0({common}) : error C1503: undefined variable \"gone\"\n"),
            ("lumen_image", f"0({common}) : error C1503: undefined variable \"gone\"\n"
                            f"0({fragment_line(tabs, 'Image', 4)}) : error C1503: undefined variable \"nope\"\n")]
    errors = shader_sources.pasted_errors(tabs, logs)
    assert [(e["tab"], e["line"]) for e in errors] == [("Common", 3), ("Image", 4)]
    [e] = shader_sources.pasted_errors(tabs, [("lumen_image", "Linker failed\nsomething else\n")])
    assert e == {"tab": "Image", "line": None, "text": "Linker failed\nsomething else"}
    log = (f"0:{fragment_line(tabs, 'Image', 4)}(9): error: `nope' undeclared\n"
           "error: linking with uncompiled/unspecialized shader\n")         # one with no line is kept too
    assert [(e["line"], e["text"]) for e in shader_sources.pasted_errors(tabs, [("lumen_image", log)])] == [
        (4, "error: `nope' undeclared"), (None, "error: linking with uncompiled/unspecialized shader")]


def test_a_pasted_shaders_boxes_are_called_by_the_name_it_was_pasted_with():
    patch = {"instances": [{"id": "shadertoy_broken_test1", "module": "shadertoy_broken_test"}], "wires": []}
    add = [{"op": "add_instance", "instance": {"module": "shadertoy_broken_test"}},
           {"op": "add_instance", "instance": {"module": "testcard"}}]
    base = {"shadertoy_broken_test": "Broken test"}.get
    out = edits.apply(patch, add, base_name=lambda raw: base(raw["module"]))
    assert [i["name"] for i in out["instances"][1:]] == ["Broken test 2", "Testcard 1"]
    patch = {"instances": [], "wires": []}                     # a name ending in a number keeps it apart
    out = edits.apply(patch, [{"op": "add_instance", "instance": {"module": "shadertoy_plasma_2"}}],
                      base_name=lambda raw: "Plasma 2")
    assert out["instances"][0]["name"] == "Plasma 2 1"


def test_edit_code_writes_the_file_its_module_came_from(tmp_path):
    first = shader_sources.pasted({"Image": GOOD}, "Plasma")
    shader_sources.add(str(tmp_path), "Plasma.json", first)
    second = shader_sources.pasted({"Image": GOOD.replace("0.25", "0.5")}, "Plasma!")      # the same id
    with pytest.raises(ManifestError, match="different shader called Plasma"):
        shader_sources.add(str(tmp_path), "Plasma.json", second)
    moved = tmp_path / "Shaders" / "Shadertoy" / "Mine"
    moved.mkdir()
    (tmp_path / "Shaders" / "Shadertoy" / "Plasma.json").rename(moved / "Plasma.json")    # filed in a folder
    m, _ = shader_sources.add(str(tmp_path), "Plasma!.json", second, replace=True)
    assert m.id == "shadertoy_plasma"
    assert sorted(p.name for p in (tmp_path / "Shaders" / "Shadertoy").rglob("*.json")) == ["Plasma.json"]
    assert "0.5" in (moved / "Plasma.json").read_text(encoding="utf-8")


# --- The real compiler, through the Host

def test_the_host_compiles_a_paste_and_maps_its_errors(tmp_path):
    ctx = standalone_context(330)
    try:
        with make_host(ctx, shader_sources.shader_dirs(str(tmp_path)), folder=str(tmp_path)) as host:
            tabs = {"Common": COMMON, "Image": BROKEN}
            m = shader_sources.load_shadertoy(shader_sources.pasted(tabs, "Broken test"), "Broken test")
            errors = shader_sources.pasted_errors(tabs, host.shader_errors(m))
            assert {(e["tab"], e["line"]) for e in errors} == {("Image", 4)}, errors     # Mesa may say more of the line
            tabs = {"Common": BROKEN_COMMON, "Image": GOOD}
            m = shader_sources.load_shadertoy(shader_sources.pasted(tabs, "Broken test"), "Broken test")
            errors = shader_sources.pasted_errors(tabs, host.shader_errors(m))
            assert {(e["tab"], e["line"]) for e in errors} == {("Common", 3)}, errors
            tabs = {"Common": COMMON, "Image": GOOD}
            m = shader_sources.load_shadertoy(shader_sources.pasted(tabs, "Good"), "Good")
            assert host.shader_errors(m) == []
    finally:
        ctx.release()


# --- Through the app

@pytest.fixture(scope="module")
def app(tmp_path_factory):
    needs_gl()
    a = App(tmp_path_factory.mktemp("settings"))
    yield a
    a.close()


def menu_modules(items):
    for it in items:
        if it.get("module"):
            yield it["label"], it["module"]
        yield from menu_modules(it.get("items") or [])


def kept(app):
    folder = os.path.join(app.json("/api/config")["settings_folder"], "Shaders", "Shadertoy")
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def test_a_broken_paste_is_kept_nowhere_and_says_each_error_at_its_line(app):
    r = app.post("/api/shader", {"name": "Broken test", "tabs": {"Image": BROKEN, "Common": COMMON, "Buffer A": "  "}})
    assert r["ok"] is False and [(e["tab"], e["line"]) for e in r["errors"]] == [("Image", 4)], r
    assert "Image line 4" in r["error"]
    assert "Broken test.json" not in kept(app)
    assert "shadertoy_broken_test" not in dict((m, n) for n, m in menu_modules(app.json("/api/state")["graph"]["menu"]))


def test_a_good_paste_has_one_name_and_edit_code_round_trips(app):
    tabs = {"Image": GOOD, "Common": COMMON}
    r = app.post("/api/shader", {"name": "  Glow   test ", "tabs": tabs})
    assert r == {"ok": True, "module": "shadertoy_glow_test", "name": "Glow test", "missing": []}
    assert "Glow test.json" in kept(app)
    menu = dict(menu_modules(app.json("/api/state")["graph"]["menu"]))
    assert menu["Glow test"] == "shadertoy_glow_test"                                # the add menu's
    assert app.post("/api/edit", {"edits": [{"op": "add_instance", "instance": {"module": "shadertoy_glow_test"}}]})["ok"]
    box = next(i for i in app.json("/api/state")["instances"] if i["module_id"] == "shadertoy_glow_test")
    assert box["name"] == "Glow test 1" and box["module"] == "Glow test" and box["pasted"] is True   # the box's

    code = app.post("/api/shader", {"code": box["id"]})                                # Edit code
    assert code == {"ok": True, "module": "shadertoy_glow_test", "name": "Glow test", "tabs": tabs}
    broken = app.post("/api/shader", {"name": "Glow test", "tabs": {"Image": BROKEN}, "edit": code["module"]})
    assert broken["ok"] is False and broken["errors"][0]["line"] == 4                 # the shader as it was
    with open(os.path.join(app.json("/api/config")["settings_folder"], "Shaders", "Shadertoy", "Glow test.json"),
              encoding="utf-8") as f:
        assert "twice(0.25)" in f.read()
    changed = {"Image": GOOD.replace("0.25", "0.5"), "Common": COMMON}
    assert app.post("/api/shader", {"name": "Glow test", "tabs": changed, "edit": code["module"]})["ok"]
    assert app.post("/api/shader", {"code": box["id"]})["tabs"] == changed             # the box runs it now
    again = next(i for i in app.json("/api/state")["instances"] if i["id"] == box["id"])
    assert again["name"] == "Glow test 1" and not again["error"]
    renamed = app.post("/api/shader", {"name": "Glow test 2", "tabs": changed, "edit": code["module"]})
    assert renamed["ok"] is False and "keeps the shader's name" in renamed["error"]
    other = app.post("/api/shader", {"name": "Glow test", "tabs": tabs})          # not an edit: refused
    assert other["ok"] is False and "different shader called Glow test" in other["error"]
    assert app.post("/api/shader", {"code": "nothing1"})["ok"] is False


def test_the_page_keeps_the_dialog_open_until_it_compiles_and_offers_edit_code():
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    dialog = page[page.index("  function pasteShaderDialog("):page.index("  // File > Settings: the ports")]
    assert '["Add and place", () => add(true)]' in dialog and "window.graphPlaceModule" in dialog
    assert "if (!r.ok) return showErrors(r);" in dialog                     # before the dialog closes
    assert "} finally {\n        buttons.forEach(b => { b.disabled = false; });" in dialog   # never stuck
    assert dialog.index("if (!r.ok) return showErrors(r);") < dialog.index('$("dialog").close();')
    assert "if (actions[i][1]) b.onclick = actions[i][1];" in dialog      # its buttons don't close it first
    assert page.count("menubar.editShaderCode(") == 2                     # the card's button, the box's menu
    assert ".instance .error { color: var(--bad); font-size: 12px; margin: 4px 0; white-space: pre-wrap; }" in page
