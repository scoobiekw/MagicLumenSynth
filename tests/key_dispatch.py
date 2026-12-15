"""The page's key dispatcher (page.html: isTyping, keyMatches, keyAction, keyScopes, keyDigit and
keyBindings) run under Node with keys.py's table, for the key tests (scoobiekw/MagicLumenSynth#451,
#452). Skips when Node isn't installed."""
import json
import os
import re
import shutil
import subprocess

import pytest

from lumensynth import keys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "lumensynth", "page.html")
NODE = shutil.which("node")
FUNCTIONS = ("isTyping", "keyMatches", "keyAction", "keyScopes", "keyDigit")


def page():
    with open(PAGE, encoding="utf-8") as f:
        return f.read()


def page_code(*functions, dispatcher=False):
    """The page's own functions, by name, and its keyBindings, as the page has them."""
    text = page()
    found = [re.search(rf"^function {name}\(.*?^}}$", text, re.S | re.M) for name in functions]
    assert all(found), [n for n, f in zip(functions, found) if not f]
    code = [f.group(0) for f in found]
    if dispatcher:
        kb = re.search(r"^const keyBindings = \(\(\) => \{.*?^\}\)\(\);$", text, re.S | re.M)
        assert kb
        code.append(kb.group(0))
    return "\n".join(code)


def node(script):
    if NODE is None:
        pytest.skip("Node isn't installed")
    done = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# A keydown's target: `pane` is the pane scope whose element holds it (or None), `inside` the
# selectors its closest() finds ("dialog", ".map-stage").
TARGET = """
const target = t => Object.assign({tagName: "DIV", isContentEditable: false,
  closest: s => (t.inside || []).includes(s) ? {} : null}, t);
const ev = e => Object.assign({ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, repeat: false,
  key: "", code: ""}, e, {target: target(e.target || {})});
"""


def dispatch(cases, extra="", setup="", probe="null"):
    """Each case is a keydown {e: {...}, menu_open?, decline?: [ids whose handler says no], up?: (a keyup)} run
    through keyBindings with a handler for every Action that records it; returns, per case,
    {"ran": [ids whose handler was called, in order], "prevented", "stopped", "probe"}. `extra` is more page
    code; `setup` runs after the handlers are registered (to replace some); `probe`, an expression,
    is read after each key, as "probe"."""
    script = f"""
const MAC = false;
let MENU_OPEN = false, DECLINE = [], RAN = [];
const document = {{querySelector: s => s === ".menu" && MENU_OPEN ? {{}} : null}};
const menubar = {{runAction: () => false}};
let LISTENER = null, KEYUP = null;
const addEventListener = (type, fn, capture) => {{
  if (type === "keydown" && capture) LISTENER = fn;
  if (type === "keyup") KEYUP = fn;
}};
{page_code(*FUNCTIONS, dispatcher=True)}
{extra}
{TARGET}
const TABLE = {json.dumps(keys.table())};
keyBindings.set(TABLE);
for (const scope of {json.dumps(list(keys.SCOPES[2:]))}) keyBindings.pane(scope, {{contains: t => t.pane === scope}});
const KEEP = {json.dumps([a.id for a in keys.ACTIONS if a.id in ("graph_paste", "graph_paste_inputs")])};
for (const a of TABLE) keyBindings.on(a.id, (e, n) => {{
  RAN.push(n == null ? a.id : a.id + ":" + n);
  if (DECLINE.includes(a.id)) return false;
}}, {{keepDefault: KEEP.includes(a.id)}});
{setup}
keyBindings.start();
const out = {json.dumps(cases)}.map(c => {{
  MENU_OPEN = !!c.menu_open; DECLINE = c.decline || []; RAN = [];
  const e = ev(c.e);
  let prevented = false, stopped = false;
  e.preventDefault = () => {{ prevented = true; }};
  e.stopPropagation = () => {{ stopped = "propagation"; }};
  e.stopImmediatePropagation = () => {{ stopped = true; }};
  (c.up ? KEYUP : LISTENER)(e);
  return {{ran: RAN, prevented, stopped, probe: {probe}}};
}});
console.log(JSON.stringify(out));
"""
    return node(script)


def ran(cases, **kw):
    """Per case, the Action that took the key (the last handler called, after any that said no), or
    None when none did."""
    return [r["ran"][-1] if r["ran"] and r["stopped"] else None for r in dispatch(cases, **kw)]
