"""Hidden and Favourite (scoobiekw/MagicLumenSynth#473, design: #267, docs/adr/0012): marks kept in
the Shaders folder's library.json by module id. Hidden modules are left out of the add menu (and so
its search) and nothing else; favourites get a ★ Favourites submenu first under Shaders. The marks
go with the Shaders folder when it moves (#266) and stay with a file moved between folders."""
import json
import os
import shutil
import subprocess
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")

from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_import  # noqa: E402
from lumensynth import shader_manager  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_shaders import run  # noqa: E402
from test_lumensynth_shaders import shader_value  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
FLAT = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(%s); }\n'
WHERE = {"ISF": "I", "Shadertoy": "S", "FFGL": "F", "MilkDrop": "M"}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def entry(mid, name, kind="ISF", *folder):
    return {"id": mid, "name": name, "version": "1.0.0", "kind": kind, "folder": list(folder)}


def labels(items):
    return [i.get("label") for i in items if not i.get("separator")]


def submenu(items, *path):
    for label in path:
        items = next(i for i in items if i.get("label") == label)["items"]
    return items


def modules(items):
    """Every module id in a menu, at any depth, in order."""
    out = []
    for i in items:
        if i.get("items"):
            out += modules(i["items"])
        elif i.get("module"):
            out.append(i["module"])
    return out


ENTRIES = [entry("isf_glow", "Glow"), entry("isf_tear", "Tear", "ISF", "Glitch"),
           entry("shadertoy_toy", "Toy", "Shadertoy"), entry("milkdrop_swirl", "Swirl", "MilkDrop", "Pack")]


# ---------------------------------------------------------------------------- the file
def test_marks_are_kept_in_library_json_by_module_id_and_unknown_ids_are_kept(tmp_path):
    root = tmp_path / "Shaders"
    assert shader_folders.marks(root) == {"hidden": frozenset(), "favourites": frozenset(), "last_import": frozenset()}
    shader_folders.set_marks(root, ["isf_glow", "isf_gone"], hidden=True)
    shader_folders.set_marks(root, ["isf_tear"], favourite=True)
    assert json.loads((root / "library.json").read_text(encoding="utf-8")) == {
        "hidden": ["isf_glow", "isf_gone"], "favourites": ["isf_tear"]}
    shader_folders.set_marks(root, ["isf_glow"], hidden=False)               # shown again: isf_gone, no file's, stays
    assert shader_folders.marks(root) == {"hidden": frozenset({"isf_gone"}), "favourites": frozenset({"isf_tear"}), "last_import": frozenset()}


def test_a_damaged_library_json_reads_as_no_marks_and_other_keys_are_kept(tmp_path):
    root = tmp_path / "Shaders"
    write(root / "library.json", "{not json")
    assert shader_folders.marks(root) == {"hidden": frozenset(), "favourites": frozenset(), "last_import": frozenset()}
    with pytest.raises(ValueError, match="can't be read"):                  # not written over: it may be mended
        shader_folders.set_marks(root, ["isf_z"], hidden=True)
    assert (root / "library.json").read_text(encoding="utf-8") == "{not json"
    write(root / "library.json", json.dumps({"hidden": "isf_x", "favourites": [1, "isf_y"], "later": {"a": 1}}))
    assert shader_folders.marks(root) == {"hidden": frozenset(), "favourites": frozenset({"isf_y"}), "last_import": frozenset()}
    shader_folders.set_marks(root, ["isf_z"], hidden=True)
    assert json.loads((root / "library.json").read_text(encoding="utf-8"))["later"] == {"a": 1}


def test_marks_made_at_once_are_all_kept(tmp_path):
    root = tmp_path / "Shaders"
    ids = [f"isf_{n}" for n in range(40)]
    threads = [threading.Thread(target=shader_folders.set_marks, args=(root, [i]), kwargs={"hidden": True}) for i in ids]
    threads += [threading.Thread(target=shader_folders.set_marks, args=(root, [i]), kwargs={"favourite": True}) for i in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert shader_folders.marks(root) == {"hidden": frozenset(ids), "favourites": frozenset(ids), "last_import": frozenset()}


def test_marks_read_again_after_the_file_changes(tmp_path):
    root = tmp_path / "Shaders"
    shader_folders.set_marks(root, ["isf_a"], hidden=True)
    assert shader_folders.marks(root)["hidden"] == {"isf_a"}
    write(root / "library.json", json.dumps({"hidden": ["isf_a", "isf_bb"], "favourites": []}))   # by hand, a copy
    assert shader_folders.marks(root)["hidden"] == {"isf_a", "isf_bb"}


# ---------------------------------------------------------------------------- the add menu
def test_hiding_a_module_leaves_it_out_of_the_add_menu_and_showing_it_brings_it_back(tmp_path):
    root = tmp_path / "Shaders"
    shader_folders.set_marks(root, ["isf_tear", "shadertoy_toy"], hidden=True)      # several at once
    menu = shader_folders.menu(ENTRIES, WHERE, shader_folders.marks(root))
    assert modules(menu) == ["isf_glow", "milkdrop_swirl"]
    assert labels(submenu(menu, "ISF")) == ["Glow"]                           # its folder went with it
    [none] = submenu(menu, "Shadertoy")
    assert none["enabled"] is False and "hidden" in none["label"].lower() and "Shader manager" in none["title"]
    shader_folders.set_marks(root, ["isf_tear", "shadertoy_toy"], hidden=False)
    assert modules(shader_folders.menu(ENTRIES, WHERE, shader_folders.marks(root))) == modules(shader_folders.menu(ENTRIES, WHERE))


def test_favourites_get_a_submenu_first_under_shaders_and_are_marked_where_they_live():
    marks = {"hidden": frozenset({"isf_glow"}), "favourites": frozenset({"milkdrop_swirl", "isf_tear", "isf_glow", "isf_gone"})}
    menu = shader_folders.menu(ENTRIES, WHERE, marks)
    assert labels(menu)[0] == "★ Favourites" and menu[0]["favourites"] is True
    # by name; a hidden favourite is hidden, a favourite no file has isn't offered
    assert [(i["label"], i["module"], i["favourite"]) for i in menu[0]["items"]] == [
        ("Swirl", "milkdrop_swirl", True), ("Tear", "isf_tear", True)]
    assert submenu(menu, "ISF", "Glitch")[0]["favourite"] is True            # where it lives too (search ranks it)
    assert "favourite" not in submenu(menu, "Shadertoy")[0]
    assert labels(shader_folders.menu(ENTRIES, WHERE, {"hidden": frozenset(), "favourites": frozenset()}))[0] == "ISF"


# ---------------------------------------------------------------------------- the Shader manager
def registry(settings):
    return Registry((TEST_MODULES,), shader_sources.shader_dirs(settings), shader_sources.find)


def test_the_managers_list_carries_the_marks_and_leaves_hidden_out_unless_asked(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Glow.fs", FLAT % "0.5")
    write(where["ISF"] / "Tear.fs", FLAT % "1.0")
    found = shader_manager.entries(registry(tmp_path), where)
    marks = {"hidden": frozenset({"isf_tear"}), "favourites": frozenset({"isf_glow"})}
    shown = shader_manager.marked(found, marks)
    assert [(e["id"], e["hidden"], e["favourite"]) for e in shown] == [("isf_glow", False, True)]
    every = shader_manager.marked(found, marks, hidden=True)
    assert [(e["id"], e["hidden"], e["favourite"]) for e in every] == [("isf_glow", False, True), ("isf_tear", True, False)]
    assert "hidden" not in found[0]                                         # the cached list isn't changed


# ---------------------------------------------------------------------------- moves
def test_marks_stay_with_a_file_moved_to_another_folder_of_its_kind(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Glitch" / "Tear.fs", FLAT % "1.0")
    write(where["ISF"] / "Glow.fs", FLAT % "0.5")
    shader_folders.set_marks(shader_folders.root(tmp_path), ["isf_tear"], hidden=True)
    shader_folders.set_marks(shader_folders.root(tmp_path), ["isf_glow"], favourite=True)
    (where["ISF"] / "Elsewhere").mkdir()
    (where["ISF"] / "Glitch" / "Tear.fs").rename(where["ISF"] / "Elsewhere" / "Tear.fs")
    (where["ISF"] / "Glow.fs").rename(where["ISF"] / "Elsewhere" / "Glow.fs")
    reg = registry(tmp_path)
    offered = [{"id": m, "name": reg.get(m).name, "version": reg.get(m).version, "kind": "ISF",
                "folder": list(reg.folder(m))} for m in ("isf_tear", "isf_glow")]
    menu = shader_folders.menu(offered, where, shader_folders.marks(shader_folders.root(tmp_path)))
    assert modules(menu) == ["isf_glow", "isf_glow"]                        # ★ Favourites, then ISF › Elsewhere
    assert submenu(menu, "ISF", "Elsewhere")[0]["favourite"] is True


@pytest.mark.parametrize("move", [True, False])
def test_marks_go_with_the_shaders_folder_when_it_moves(tmp_path, move):
    settings, new = tmp_path / "settings", tmp_path / "Big" / "Shaders"
    write(shader_folders.folders(settings)["ISF"] / "Glow.fs", FLAT % "0.5")
    shader_folders.set_marks(shader_folders.root(settings), ["isf_glow", "isf_gone"], hidden=True)
    shader_folders.set_marks(shader_folders.root(settings), ["isf_tear"], favourite=True)
    before = shader_folders.marks(shader_folders.root(settings))
    out = shader_import.relocate(settings, str(new), move=move)
    assert shader_folders.root(settings) == new
    if move:
        assert out["moved"] == {str(settings / "Shaders" / "ISF" / "Glow.fs"): str(new / "ISF" / "Glow.fs")}   # shaders only
        assert shader_folders.marks(new) == before
        assert not (settings / "Shaders" / "library.json").exists()
    else:                                                                    # the new one starts with what it holds
        assert shader_folders.marks(new) == {"hidden": frozenset(), "favourites": frozenset(), "last_import": frozenset()}
        assert shader_folders.marks(settings / "Shaders") == before


def test_moving_into_a_shaders_folder_with_marks_of_its_own_keeps_both(tmp_path):
    settings, new = tmp_path / "settings", tmp_path / "Other"
    shader_folders.set_marks(shader_folders.root(settings), ["isf_a"], hidden=True)
    shader_folders.set_marks(new, ["isf_b"], hidden=True)
    shader_folders.set_marks(new, ["isf_c"], favourite=True)
    shader_import.relocate(settings, str(new), move=True)
    assert shader_folders.marks(new) == {"hidden": frozenset({"isf_a", "isf_b"}), "favourites": frozenset({"isf_c"}), "last_import": frozenset()}


# ---------------------------------------------------------------------------- the host and the app
def test_a_patch_using_a_hidden_module_opens_and_runs_it_and_the_add_menu_leaves_it_out(tmp_path):
    where = shader_folders.folders(tmp_path)
    write(where["ISF"] / "Tear.fs", FLAT % "1.0")
    write(where["ISF"] / "Glow.fs", FLAT % "0.5")
    shader_folders.set_marks(shader_folders.root(tmp_path), ["isf_tear"], hidden=True)
    shader_folders.set_marks(shader_folders.root(tmp_path), ["isf_glow"], favourite=True)
    ctx = standalone_context(330)
    try:
        with Host((32, 18), ctx=ctx, module_dirs=[TEST_MODULES], folder=str(tmp_path)) as host:
            host.load_patch({"instances": [{"id": "t", "module": "isf_tear"}], "wires": []})
            run(host, 1)
            assert shader_value(host.read_output("t")[0, 0, :3]) == pytest.approx([1.0, 1.0, 1.0], abs=0.01)
            menu = node_graph.describe(host)["menu"]
            shaders = submenu(menu, "Shaders")
            assert labels(shaders)[0] == "★ Favourites" and modules(shaders[:1]) == ["isf_glow"]
            assert "isf_tear" not in modules(menu)
            assert any(m["id"] == "isf_tear" for m in node_graph.describe(host)["modules"])    # still a module
            host.apply_edits([{"op": "add_instance", "instance": {"module": "isf_tear", "position": [0, 0]}}])
            assert sum(i.manifest.id == "isf_tear" for i in host.graph.instances.values()) == 2
    finally:
        ctx.release()


def test_the_app_marks_several_at_once_and_lists_them(tmp_path):
    needs_gl()
    settings = tmp_path / "settings"
    where = shader_folders.folders(settings)
    for name in ("Glow", "Tear", "Wave"):
        write(where["ISF"] / f"{name}.fs", FLAT % "0.5")
    app = App(settings)
    try:
        assert app.post("/api/shader_marks", {"ids": ["isf_tear", "isf_wave"], "hidden": True})["ok"] is True
        assert app.post("/api/shader_marks", {"ids": ["isf_glow"], "favourite": True})["ok"] is True
        listed = app.json("/api/shaders")
        assert [(e["id"], e["favourite"]) for e in listed["shaders"]] == [("isf_glow", True)]
        assert listed["hidden"] == 2
        every = app.json("/api/shaders?hidden=1")["shaders"]
        assert [(e["id"], e["hidden"]) for e in every] == [("isf_glow", False), ("isf_tear", True), ("isf_wave", True)]
        menu = app.json("/api/state")["graph"]["menu"]
        assert "isf_tear" not in modules(menu) and modules(submenu(menu, "Shaders")[:1]) == ["isf_glow"]
        assert app.post("/api/shader_marks", {"ids": ["isf_tear"], "hidden": False})["ok"] is True
        assert "isf_tear" in modules(app.json("/api/state")["graph"]["menu"])
        assert app.post("/api/shader_marks", {"ids": "isf_x", "hidden": True})["ok"] is False
        assert app.post("/api/shader_marks", {"ids": ["isf_x"]})["ok"] is False      # neither mark
        assert json.loads((settings / "Shaders" / "library.json").read_text(encoding="utf-8")) == {
            "hidden": ["isf_wave"], "favourites": ["isf_glow"]}
    finally:
        app.close()


def test_a_damaged_library_json_isnt_moved_or_lost_with_the_shaders_folder(tmp_path):
    settings, new = tmp_path / "settings", tmp_path / "Other"
    write(shader_folders.root(settings) / "library.json", '{"hidden": ["isf_a"],}')
    shader_import.relocate(settings, str(new), move=True)
    assert (settings / "Shaders" / "library.json").read_text(encoding="utf-8") == '{"hidden": ["isf_a"],}'
    assert not (new / "library.json").exists()


def test_the_marks_arent_sorted_in_as_a_loose_shadertoy_export(tmp_path):
    shader_folders.set_marks(shader_folders.root(tmp_path), ["isf_a"], hidden=True)
    write(shader_folders.root(tmp_path) / "Loose.json", "{}")
    shader_import.prepare(tmp_path)
    assert (shader_folders.folders(tmp_path)["Shadertoy"] / "Loose.json").is_file()     # a loose one still is
    assert shader_folders.marks(shader_folders.root(tmp_path))["hidden"] == {"isf_a"}


# ---------------------------------------------------------------------------- the pane (page.html)
def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


def test_rows_are_picked_one_by_click_more_by_ctrl_and_a_run_by_shift():
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to run the page's script")
    text = page()
    pick = text[text.index("function shaderPick("):text.index("const shaderManagerPanel")]
    script = pick + """
      const order = ["a", "b", "c", "d", "e"], ids = s => [...s].sort();
      console.log(JSON.stringify([
        ids(shaderPick(order, new Set(["a"]), "a", "c", {})),
        ids(shaderPick(order, new Set(["a"]), "a", "c", {add: true})),
        ids(shaderPick(order, new Set(["a", "c"]), "c", "c", {add: true})),
        ids(shaderPick(order, new Set(["a"]), "b", "d", {range: true})),
        ids(shaderPick(order, new Set(["a"]), "d", "b", {range: true, add: true})),
        ids(shaderPick(order, new Set(), null, "c", {range: true})),
      ]));"""
    done = subprocess.run([node, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [["c"], ["a", "c"], ["a"], ["b", "c", "d"], ["a", "b", "c", "d"], ["c"]]


def test_the_pane_marks_the_rows_picked_and_lists_hidden_ones_on_asking():
    text = page()
    pane = text[text.index("const shaderManagerPanel"):]
    pane = pane[:pane.index("  return {update};")]
    assert 'api("/api/shader_marks", {ids: these.map(e => e.id), [what]: on})' in pane
    assert 'mark("hidden")' in pane and 'mark("favourite")' in pane
    assert '"&hidden=1"' in pane and "Show hidden" in pane
    assert '" hidden"' in pane and "★" in pane
