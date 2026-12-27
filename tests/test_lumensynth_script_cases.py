"""The TouchOSC layout's Lua scripts and the web controller's ports of them act alike (#722): each
case of tests/script_cases.py (a control, what it hears and is touched with -> what it shows and
sends) run in Lua 5.1 (lupa), as TouchOSC runs the scripts, and in Node, as the page runs its ports.
Every script the page ports has cases; a script or a port changed alone fails them."""
import math
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import script_cases  # noqa: E402
import touchosc_js  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from script_cases import CASES  # noqa: E402
from touchosc_lua import Scene  # noqa: E402

IDS = [c["id"] for c in CASES]


def plain(v):
    """A value as both runtimes give it, comparable: numbers to 6 places, Lua's 3 and 3.0 alike."""
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 6) + 0.0 if math.isfinite(v) else v
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    return v


def wanted(case):
    return [plain(s[1]) for s in case["steps"] if s[0] == "expect"]


def lua_seen(case):
    return Scene(case).run()


@pytest.fixture(scope="module")
def js_seen():
    return dict(zip(IDS, touchosc_js.run(CASES)))


def check(case, seen):
    want = wanted(case)
    for k, (w, s) in enumerate(zip(want, plain(seen))):
        assert "error" not in s, f"expect {k + 1}: {s['error']}"
        assert s == w, f"expect {k + 1}"
    assert len(seen) == len(want)


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_lua_script_acts_as_the_case_says(case):
    pytest.importorskip("lupa.lua51")
    check(case, lua_seen(case))


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_pages_port_acts_as_the_case_says(case, js_seen):
    check(case, js_seen[case["id"]])


def test_every_script_the_page_ports_has_cases():
    scripts = {n[:-len("_SCRIPT")] for n, v in vars(touchosc_export).items() if n.endswith("_SCRIPT") and isinstance(v, str)}
    covered = {n for c in CASES for n in c["names"]}
    assert scripts and scripts | {"TEXT"} <= covered, sorted(scripts | {"TEXT"} - covered)
    ported = touchosc_js.page()
    assert all(f"\nB.{n} = " in ported for n in covered)


# Deliberate drifts: one side changed alone, its cases must fail. (script, the text, its change)
LUA_DRIFTS = [
    ("LIT", "Color(0.85, 0.12, 0.12)", "Color(0.85, 0.12, 0.2)"),
    ("CHOICE", "picked = i - 1", "picked = i"),
    ("NEST_BUTTON", "if count == place then return n end", "if count == place then return n + 1 end"),
    ("TAB", 'kept[#kept + 1] = self.name .. ":" .. step', 'kept[#kept + 1] = self.name .. "=" .. step'),
    ("JOYSTICK", "m = math.min(m * m, 1)", "m = math.min(m, 1)"),
    ("CARD", "value[5], self.color.a)", "value[5], 1)"),
    ("BYPASS", 'l.values.text = "Bypassed"', 'l.values.text = "Off"'),
    ("MENU", "m.visible = not m.visible", "m.visible = true"),
    ("BAR", "local DIM = 0.5", "local DIM = 0.7"),
]
JS_DRIFTS = [
    ("LIT", "Color(0.85, 0.12, 0.12)", "Color(0.85, 0.12, 0.2)"),
    ("CHOICE", "if (same) picked = i;", "if (same) picked = i + 1;"),
    ("NEST_BUTTON", "filter(n => !row[n])[place - 1] ?? 0;", "filter(n => !row[n])[place] ?? 0;"),
    ("TAB", 'kept.push(self.name + ":" + step);', 'kept.push(self.name + "=" + step);'),
    ("JOYSTICK", "m = Math.min(m * m, 1);", "m = Math.min(m, 1);"),
    ("CARD", "value[4], self.color.a);", "value[4], 1);"),
    ("BYPASS", '"Bypassed" : "Bypass"', '"Off" : "Bypass"'),
    ("MENU", "menu.visible = !menu.visible", "menu.visible = true"),
    ("BAR", "item === page[1] ? 1 : DIM", "item === page[1] ? DIM : 1"),
]


def failing(cases, seen):
    out = []
    for c, s in zip(cases, seen):
        try:
            check(c, s)
        except AssertionError:
            out.append(c["id"])
    return out


@pytest.mark.parametrize("name,old,new", LUA_DRIFTS, ids=[d[0] for d in LUA_DRIFTS])
def test_a_lua_script_changed_alone_fails_its_cases(name, old, new):
    pytest.importorskip("lupa.lua51")
    original = script_cases.script(name)
    assert original.count(old) == 1
    cases = [dict(c, script=c["script"].replace(original, original.replace(old, new)))
             for c in CASES if name in c["names"]]
    assert cases and failing(cases, [lua_seen(c) for c in cases])


@pytest.mark.parametrize("name,old,new", JS_DRIFTS, ids=[d[0] for d in JS_DRIFTS])
def test_a_port_changed_alone_fails_its_cases(name, old, new):
    html = touchosc_js.page()
    assert html.count(old) == 1
    cases = [c for c in CASES if name in c["names"]]
    assert cases and failing(cases, touchosc_js.run(cases, html.replace(old, new)))
