"""The node graph's add menu searches (#435): typing while it is open lists every item that matches, at
any depth, flat, best match first; Enter adds the top one, the arrows move, Esc closes. Tab with the
graph focused (and no Group selected: Tab opens that) opens it at the pointer.

The page's own menuSearch and menubar run here under Node (skipped where there is none), on a few
DOM stand-ins: the menu is a <ul> of <li>s, which is all they touch."""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import keys  # noqa: E402


def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


def menu_source():
    """The page's menuSearch and menubar, as written there; menubar also hands out its key handler."""
    text = page()
    start = text.index("function menuSearch(")
    end_mark = "  return {start, refresh, popup, dialog, editShaderCode, runAction, settings: settingsDialog};\n})();"
    end = text.index(end_mark, start) + len(end_mark)
    return text[start:end].replace("return {start, refresh, popup, dialog, editShaderCode, runAction, settings: settingsDialog};",
                                   "return {start, refresh, popup, dialog, editShaderCode, runAction, onKey};")


DOM = """
class ClassList { constructor() { this.s = new Set(); } add(c) { this.s.add(c); } remove(c) { this.s.delete(c); }
  toggle(c, on) { (on === undefined ? !this.s.has(c) : on) ? this.s.add(c) : this.s.delete(c); } contains(c) { return this.s.has(c); } }
class El {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {}; this.dataset = {};
                     this.style = {}; this.classList = new ClassList(); this.parent = null; this.textContent = ""; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  append(...kids) { for (const k of kids) { k.parent = this; this.children.push(k); } }
  remove() { if (this.parent) this.parent.children.splice(this.parent.children.indexOf(this), 1); this.parent = null; }
  set innerHTML(h) { this.children = []; this.append(new El("span"), new El("span")); }
  get firstChild() { return this.children[0]; }
  get lastChild() { return this.children[this.children.length - 1]; }
  get offsetWidth() { return 200; } get offsetHeight() { return 100; }
  getBoundingClientRect() { return {left: 0, top: 0, right: 200, bottom: 20}; }
  contains() { return false; }
}
const window = globalThis, innerWidth = 1000, innerHeight = 800, WINDOW = "main";
const document = {createElement: t => new El(t), body: new El("body"), activeElement: null};
const $ = () => new El("div");
const uiZoom = () => 1, unzoom = v => v;      // the page's Interface size (#406): 100 %
"""

# the add menu's shape (node_graph.add_menu): categories, Shaders' folders nested, then the Groups
SCENE = """
const added = [];
const item = label => ({label, title: label, fn: () => added.push(label)});
const items = [{label: "Filters", items: [item("Edges"), item("Blur")]},
               {label: "Shaders", items: [{label: "Shadertoy", items: [item("Ledge"), item("Edge glow")]}]},
               {label: "Groups", items: [item("Hedge maze"), {label: "(empty)", enabled: false}]},
               {label: "Plugins", enabled: false, items: [item("Edge plugin")]}];     // greyed out: not searched
let stopped = 0;
const press = key => menubar.onKey({key, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, repeat: false,
                                    preventDefault() {}, stopPropagation() { stopped++; }});
const type = text => [...text].forEach(press);
const menus = () => document.body.children;
const shown = () => menus().length ? menus()[0].children.map(li => li.firstChild.textContent) : null;
const where = () => menus()[0].children.map(li => li.lastChild.textContent);
const active = () => menus()[0].children.findIndex(li => li.classList.contains("active"));
menubar.popup(items, 10, 10, {search: true});
"""


def run_js(body):
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to run the page's script")
    script = f"{DOM}\n{menu_source()}\n{SCENE}\nconsole.log(JSON.stringify((() => {{ {body} }})()));"
    done = subprocess.run([node, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_typing_lists_every_match_at_any_depth_flat_best_first():
    r = run_js("""
      const before = shown(), hint = menus()[0].dataset.search;
      type("edg");
      return {before, hint, after: shown(), where: where(), active: active(), query: menus()[0].dataset.search, stopped};
    """)
    assert r["before"] == ["Filters", "Shaders", "Groups", "Plugins"] and r["hint"] == "Type to search…"
    # starts with it (shorter first), then the rest; a disabled item (or one in a disabled submenu) and
    # the submenus themselves never
    assert r["after"] == ["Edges", "Edge glow", "Ledge", "Hedge maze"], r
    assert r["where"] == ["Filters", "Shaders › Shadertoy", "Shaders › Shadertoy", "Groups"]
    assert r["active"] == 0 and r["query"] == "edg"          # the best match is the one Enter adds
    assert r["stopped"] == 3                                 # typed keys aren't the graph's too (B, F, Del)


def test_enter_adds_the_top_match_and_closes():
    r = run_js('type("edg"); press("Enter"); return {added, open: menus().length};')
    assert r == {"added": ["Edges"], "open": 0}


def test_the_arrows_move_then_enter_adds_that_one():
    r = run_js('type("edg"); press("ArrowDown"); press("ArrowDown"); const a = active(); press("Enter"); return {a, added};')
    assert r == {"a": 2, "added": ["Ledge"]}


def test_esc_closes_adding_nothing():
    r = run_js('type("edg"); press("Escape"); return {added, open: menus().length};')
    assert r == {"added": [], "open": 0}


def test_no_match_says_so_and_backspace_brings_the_categories_back():
    r = run_js("""
      type("zz"); const none = shown(); press("Enter");
      press("Backspace"); press("Backspace");
      return {none, added, back: shown(), hint: menus()[0].dataset.search};
    """)
    assert r["none"] == ["No match"] and r["added"] == []
    assert r["back"] == ["Filters", "Shaders", "Groups", "Plugins"] and r["hint"] == "Type to search…"


def test_every_word_typed_must_match():
    r = run_js('type("edge gl"); return shown();')
    assert r == ["Edge glow"]


def test_tab_opens_the_add_menu_at_the_pointer_and_help_lists_it():
    text = page()
    pane = text[text.index("const graphPane = (() => {"):]
    add_menu = pane[pane.index("  function addMenu(e) {"):pane.index("  function height(b)")]
    assert "menubar.popup(items(graph.menu || []), e.clientX, e.clientY, {search: true})" in add_menu
    assert "function addMenuAtPointer()" in add_menu and "pointerAt ||" in add_menu
    # Tab: a selected Group first (it opens), else the add menu
    tab = pane[pane.index('keyBindings.on("graph_open",'):]
    tab = tab[:tab.index("\n    });")]
    assert tab.index("openGroup([...selected][0])") < tab.index("addMenuAtPointer()")
    assert keys.keys_of("graph_open") == ["Tab"] and "add menu" in keys.BY_ID["graph_open"].label


def test_tab_again_closes_it_and_backspace_with_nothing_typed_keeps_it():
    r = run_js('press("Backspace"); const kept = shown(); press("Tab"); return {kept, open: menus().length, added};')
    assert r == {"kept": ["Filters", "Shaders", "Groups", "Plugins"], "open": 0, "added": []}


def test_past_30_matches_it_says_how_many_more():
    r = run_js("""
      menubar.popup([{label: "Shaders", items: Array.from({length: 45}, (_, i) => item(`Wave ${i}`))}], 0, 0, {search: true});
      type("wave"); return shown();
    """)
    assert len(r) == 31 and r[-1] == "15 more: type more of the name", r


def test_favourites_come_first_and_are_listed_once_and_hidden_ones_never():
    """#473: the add menu (shader_folders.menu) leaves hidden modules out, so the search can't find them;
    its ★ Favourites submenu repeats a favourite that is listed where it lives too, marked favourite."""
    r = run_js("""
      const fav = label => ({...item(label), favourite: true});
      menubar.popup([{label: "Shaders", items: [
                        {label: "★ Favourites", favourites: true, items: [fav("Wave glow"), fav("Zap wave")]},
                        {label: "ISF", items: [item("Wave"), fav("Wave glow"), fav("Zap wave")]}]},
                     {label: "Filters", items: [item("Waves")]}], 0, 0, {search: true});
      type("wave"); const found = shown(), at = where(); press("Enter");
      return {found, at, added};
    """)
    assert r["found"] == ["Wave glow", "Zap wave", "Wave", "Waves"], r      # favourites first, each best-first
    assert r["at"][:2] == ["Shaders › ISF", "Shaders › ISF"]               # where it lives, not ★ Favourites
    assert r["added"] == ["Wave glow"]


def test_the_add_menu_carries_each_items_favourite_mark_to_the_search():
    text = page()
    pane = text[text.index("const graphPane = (() => {"):]
    add_menu = pane[pane.index("  function addMenu(e) {"):pane.index("  function height(b)")]
    assert "favourite: it.favourite" in add_menu
