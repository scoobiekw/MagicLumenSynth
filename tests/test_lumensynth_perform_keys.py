"""The Performing keys (scoobiekw/MagicLumenSynth#399): Space takes on the selected (or last-used)
Bus router, 1-9 put an input on its Preview, Shift+1-9 cut one to its Program, T taps the tempo,
each sending what the page's own buttons (and OSC) send, never while typing in a field, and T not
while the Mapping view has the focus. Help > Keyboard shortcuts lists them under Performing.

The page's key logic (performKey, performRouter in page.html) runs here under Node, when it is
installed, with the page's config as /api/config gives it."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import menu  # noqa: E402
from lumensynth.bus_router import BUSES  # noqa: E402

NODE = shutil.which("node")
PERFORMING = [["Space", "Take on the selected Bus router (or the last one used)"],
              ["1 – 9", "Put that input on the Bus router's Preview"],
              ["Shift+1 – 9", "Cut that input to the Bus router's Program"],
              ["T", "Tap tempo (not while the Mapping view has the focus)"]]


def test_help_lists_the_performing_keys_under_a_heading_of_their_own():
    shortcuts = menu.build("main", {})["shortcuts"]
    at = shortcuts.index(["Performing"])
    assert shortcuts[at + 1:at + 1 + len(PERFORMING)] == PERFORMING
    assert ["B", "Bypass the node graph's selected boxes, or bring them back (while it has the focus)"] in shortcuts


def test_the_shortcuts_dialog_shows_a_heading_row():
    page = open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8").read()
    assert "if (row.length === 1)" in page            # ["Performing"]: a heading across both columns


def page_functions():
    page = open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8").read()
    found = [re.search(rf"^function {name}\(.*?^}}$", page, re.S | re.M) for name in ("isTyping", "isBusRouter", "performKey", "performRouter")]
    assert all(found)
    return "\n".join(f.group(0) for f in found)


CFG = {"control": {"param": "/lumensynth/{instance}/{param}", "tap": "/lumensynth/tap"},
       "router": {"buses": list(BUSES)}}


def run_js(cases):
    """Each case's result from the page's own functions: performKey(event, router) for a key,
    performRouter(state, last) for a router pick."""
    if NODE is None:
        pytest.skip("Node isn't installed")
    script = f"""
const CFG = {json.dumps(CFG)};
const paramAddress = (iid, pid) => CFG.control.param.replace("{{instance}}", iid).replace("{{param}}", pid);
{page_functions()}
const target = t => Object.assign({{tagName: "DIV", isContentEditable: false, closest: s => (t.inside || []).includes(s) ? {{}} : null}}, t);
const out = {json.dumps(cases)}.map(c => c.key
  ? performKey(Object.assign({{ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, repeat: false,
                               defaultPrevented: false}}, c.key, {{target: target(c.key.target || {{}})}}), c.router)
  : performRouter(c.state, c.last));
console.log(JSON.stringify(out));
"""
    done = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


ROUTER = {"id": "router1", "inputs": [f"input{n}" for n in range(1, 10)]}


def key(k, code, router=ROUTER, **more):
    return {"key": {"key": k, "code": code, **more}, "router": router}


def test_each_performing_key_sends_what_its_button_does():
    assert run_js([key(" ", "Space"), key("3", "Digit3"), key("#", "Digit3", shiftKey=True),
                   key("9", "Numpad9"), key("t", "KeyT"), key("T", "KeyT", shiftKey=True),
                   key("PageDown", "Numpad3")]) == [
        ["/lumensynth/router1/take", 1],          # the Take button's
        ["/lumensynth/router1/preview", 3],       # Preview's input 3 button
        ["/lumensynth/router1/program", 3],       # Program's input 3 button: a cut at the quantize point
        ["/lumensynth/router1/preview", 9],
        ["/lumensynth/tap"],                      # the Tap button's
        None,                                     # Shift+T: not a Performing key
        None]                                     # Shift+number pad 3 on Windows: not Program's 3, nor Preview's


def test_a_digit_past_the_bus_routers_last_input_does_nothing():
    three = {"id": "router1", "inputs": ["input1", "input2", "input3"]}
    got = run_js([key("3", "Digit3", router=three), key("4", "Digit4", router=three),
                  key("&", "Digit7", router=three, shiftKey=True)])
    assert got == [["/lumensynth/router1/preview", 3], None, None]     # no cut to black on air


def test_no_performing_key_acts_while_typing_in_a_field_or_in_a_dialog():
    keys = [(" ", "Space"), ("3", "Digit3"), ("t", "KeyT")]
    fields = [{"tagName": "INPUT"}, {"tagName": "TEXTAREA"}, {"tagName": "SELECT"}, {"isContentEditable": True},
              {"tagName": "BUTTON", "inside": ["dialog"]}]
    got = run_js([key(k, code, target=f) for f in fields for k, code in keys])
    assert got == [None] * len(fields) * len(keys)


def test_t_doesnt_tap_while_the_mapping_view_has_the_focus_but_the_other_keys_do():
    got = run_js([key("t", "KeyT", target={"inside": [".map-stage"]}), key(" ", "Space", target={"inside": [".map-stage"]})])
    assert got == [None, ["/lumensynth/router1/take", 1]]


def test_modifiers_repeats_and_keys_already_handled_leave_it_alone():
    got = run_js([key(" ", "Space", ctrlKey=True), key("1", "Digit1", altKey=True), key("t", "KeyT", metaKey=True),
                  key(" ", "Space", repeat=True), key("t", "KeyT", defaultPrevented=True), key("0", "Digit0")])
    assert got == [None] * 6


def test_with_no_bus_router_only_t_acts():
    got = run_js([{"key": {"key": " ", "code": "Space"}, "router": None},
                  {"key": {"key": "2", "code": "Digit2"}, "router": None},
                  {"key": {"key": "t", "code": "KeyT"}, "router": None}])
    assert got == [None, None, ["/lumensynth/tap"]]


def bus_router(iid):
    return {"id": iid, "inputs": ["input1", "input2"], "params": [{"id": b} for b in BUSES] + [{"id": "take"}]}


def test_the_router_is_the_selected_one_else_the_last_used_else_the_only_one():
    routers = [bus_router("r1"), bus_router("r2")]
    other = {"id": "pattern1", "params": [{"id": "speed"}]}
    state = lambda sel, *insts: {"instances": list(insts), "selection": {"instance": sel, "n": 1} if sel else None}  # noqa: E731
    assert run_js([{"state": state("r2", *routers, other), "last": "r1"},       # selected wins
                   {"state": state("pattern1", *routers, other), "last": "r1"},  # a box that isn't one: the last used
                   {"state": state(None, *routers), "last": "gone"},             # last used deleted, two to choose from
                   {"state": state(None, routers[0], other), "last": None},      # the only one
                   {"state": state(None, other), "last": None}]) == ["r2", "r1", None, "r1", None]
