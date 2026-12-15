"""The Performing keys (scoobiekw/MagicLumenSynth#399, on the table of Actions since #452): Space
takes on the selected (or last-used) Bus router, 1-9 put an input on its Preview, Shift+1-9 cut one
to its Program, T taps the tempo, each sending what the page's own buttons (and OSC) send, never
while typing in a field, in a dialog or with a menu open, and T not while the Mapping view has the
focus. Help > Keyboard shortcuts lists them under Performing.

The page's own dispatcher and Performing handlers (keyBindings, performKeys, performSend,
performRouter in page.html) run here under Node, when it is installed, with the page's config as
/api/config gives it."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import dispatch  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth.bus_router import BUSES  # noqa: E402

PERFORMING = [["Space", "Take on the selected Bus router (or the last one used)"],
              ["1 – 9", "Put that input on the Bus router's Preview"],
              ["Shift+1 – 9", "Cut that input to the Bus router's Program"],
              ["T", "Tap tempo (not while the Mapping view has the focus)"]]


def test_help_lists_the_performing_keys_under_a_heading_of_their_own():
    shortcuts = menu.build("main", {})["shortcuts"]
    at = shortcuts.index(["Performing"])
    assert shortcuts[at + 1:at + 1 + len(PERFORMING)] == PERFORMING
    graph = shortcuts.index(["Node graph"])
    assert ["B", "Bypass the node graph's selected boxes, or bring them back"] in shortcuts[graph:]


def test_the_shortcuts_dialog_shows_a_heading_row():
    page = open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8").read()
    assert "if (row.length === 1)" in page            # ["Performing"]: a heading across both columns


CFG = {"control": {"param": "/lumensynth/{instance}/{param}", "tap": "/lumensynth/tap"},
       "router": {"buses": list(BUSES)}}


def sent(cases):
    """What each key sends, through the page's own dispatcher and Performing handlers."""
    extra = f"""
const CFG = {json.dumps(CFG)};
const paramAddress = (iid, pid) => CFG.control.param.replace("{{instance}}", iid).replace("{{param}}", pid);
let STATE = null, SENT = null, lastBusRouter = null;
const send = (...m) => {{ SENT = m; }};
{page_code("isBusRouter", "performRouter", "performSend", "performKeys")}
"""
    out = []
    for c in cases:
        router = c.get("router", ROUTER)
        insts = [dict(router, params=[{"id": b} for b in BUSES] + [{"id": "take"}])] if router else []
        setup = f"STATE = {json.dumps({'instances': insts, 'selection': None})}; performKeys();"
        out.append(dispatch([{"e": c["e"]}], extra=extra, setup=setup, probe="SENT")[0]["probe"])
    return out


ROUTER = {"id": "router1", "inputs": [f"input{n}" for n in range(1, 10)]}


def key(k, code, router=ROUTER, **more):
    return {"e": {"key": k, "code": code, **more}, "router": router}


def test_each_performing_key_sends_what_its_button_does():
    assert sent([key(" ", "Space"), key("3", "Digit3"), key("#", "Digit3", shiftKey=True),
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
    got = sent([key("3", "Digit3", router=three), key("4", "Digit4", router=three),
                key("&", "Digit7", router=three, shiftKey=True)])
    assert got == [["/lumensynth/router1/preview", 3], None, None]     # no cut to black on air


def test_no_performing_key_acts_while_typing_in_a_field_in_a_dialog_or_with_a_menu_open():
    ks = [(" ", "Space"), ("3", "Digit3"), ("t", "KeyT")]
    fields = [{"tagName": "INPUT"}, {"tagName": "TEXTAREA"}, {"tagName": "SELECT"}, {"isContentEditable": True},
              {"tagName": "BUTTON", "inside": ["dialog"]}]
    got = sent([key(k, code, target=f) for f in fields for k, code in ks])
    assert got == [None] * len(fields) * len(ks)
    menu_open = dispatch([{"e": {"key": " ", "code": "Space"}, "menu_open": True}])
    assert menu_open[0]["ran"] == []


def test_t_doesnt_tap_while_the_mapping_view_has_the_focus_but_the_other_keys_do():
    got = sent([key("t", "KeyT", target={"inside": [".map-stage"]}), key(" ", "Space", target={"inside": [".map-stage"]})])
    assert got == [None, ["/lumensynth/router1/take", 1]]


def test_modifiers_and_other_keys_leave_it_alone():
    got = sent([key(" ", "Space", ctrlKey=True), key("1", "Digit1", altKey=True), key("t", "KeyT", metaKey=True),
                key("0", "Digit0")])
    assert got == [None] * 4


def test_with_no_bus_router_only_t_acts():
    got = sent([key(" ", "Space", router=None), key("2", "Digit2", router=None), key("t", "KeyT", router=None)])
    assert got == [None, None, ["/lumensynth/tap"]]


def test_the_performing_keys_are_the_tables():
    assert {a.id for a in keys.ACTIONS if a.scope == keys.PERFORMING} == {"take", "preview_input", "program_input", "tap_tempo"}


def run_router(cases):
    script = page_code("isBusRouter", "performRouter") + f"""
const CFG = {json.dumps(CFG)};
console.log(JSON.stringify({json.dumps(cases)}.map(c => performRouter(c.state, c.last))));
"""
    return node(script)


def bus_router(iid):
    return {"id": iid, "inputs": ["input1", "input2"], "params": [{"id": b} for b in BUSES] + [{"id": "take"}]}


def test_the_router_is_the_selected_one_else_the_last_used_else_the_only_one():
    routers = [bus_router("r1"), bus_router("r2")]
    other = {"id": "pattern1", "params": [{"id": "speed"}]}
    state = lambda sel, *insts: {"instances": list(insts), "selection": {"instance": sel, "n": 1} if sel else None}  # noqa: E731
    assert run_router([{"state": state("r2", *routers, other), "last": "r1"},       # selected wins
                   {"state": state("pattern1", *routers, other), "last": "r1"},  # a box that isn't one: the last used
                   {"state": state(None, *routers), "last": "gone"},             # last used deleted, two to choose from
                   {"state": state(None, routers[0], other), "last": None},      # the only one
                   {"state": state(None, other), "last": None}]) == ["r2", "r1", None, "r1", None]
