"""The web controller's ports of the TouchOSC layout's Lua scripts (web_controller.html: its Lua
helpers, B.* and attach) run under Node, for tests/script_cases.py (#722): the same scene as
tests/touchosc_lua.py's Scene, the scripted control in a tree of controls that only record what
they're told, its clock (getMillis) and sendOSC stood in for. Skips when Node isn't installed."""
import json
import os
import shutil
import subprocess

import pytest

from lumensynth import page_source

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
RULE = "// ------------------------------------------------------------ "


def page():
    return page_source.controller_text()            # as it is served: its script files joined


def port_code(html):
    """The page's code a port needs: its Lua helpers, B.* and attach, as the page has them."""
    helpers = html[html.index(RULE + "Lua's ways"):html.index(RULE + "the layout's nodes")]
    ports = html[html.index("const B = {};"):html.index("window.__lumen = {B")]
    return helpers + ports


# The scene: as the page's Node, a value set is clamped and, when it changed, calls the control's
# onValueChanged; unlike it, a message's own sends aren't the script's and aren't stood in for.
HARNESS = r"""
class N {
  constructor(spec, parent) {
    this.parent = parent; this.name = spec.name; this.tag = spec.tag; this.type = spec.type;
    this.visible = spec.visible; this.interactive = spec.interactive; this.steps = spec.steps;
    this.textSize = spec.textSize; this.orientation = spec.orientation; this.props = {script: ""}; this.env = null; this.notified = [];
    const c = spec.color, f = spec.frame;
    this.rgb = Color(c[0], c[1], c[2], c[3]);
    this.frame = {x: f[0], y: f[1], w: f[2], h: f[3]};
    this.vals = Object.assign({}, spec.values);
    this.messages = {OSC: spec.messages.map(on => ({enabled: on}))};
    this.children = spec.children.map(s => new N(s, this));
  }
  get color() { const c = this.rgb; return Color(c.r, c.g, c.b, c.a); }
  set color(c) { this.rgb = Color(c.r, c.g, c.b, c.a); }
  get values() {
    const node = this;
    return new Proxy(this.vals, {get: (t, k) => t[k], set(t, k, v) { node.set(k, v); return true; }});
  }
  set(key, v) {
    if (key === "touch") v = !!v;
    else if (key === "text") v = tostr(v);
    else {
      v = tonum(v); if (v === null) return;
      v = this.type === "RADIO" ? Math.max(-1, Math.min(this.steps - 1, Math.floor(v))) : Math.max(0, Math.min(1, v));
    }
    if (this.vals[key] === v) return;
    this.vals[key] = v;
    if (this.env && this.env.onValueChanged) this.env.onValueChanged(key);
  }
  findByName(name, recursive) {
    for (const c of this.children) if (c.name === name) return c;
    if (recursive) for (const c of this.children) { const f = c.findByName(name, true); if (f) return f; }
    return null;
  }
  notify(key, value) {
    if (this.env) { if (this.env.onReceiveNotify) this.env.onReceiveNotify(key, value); }
    else this.notified.push(value === undefined ? [key] : [key, value]);
  }
}

function run(c) {
  now = 0; sent = []; errors = [];
  root = new N(c.tree, null);
  const find = name => name === root.name ? root : root.findByName(name, true);
  const self = find(c.self);
  let took = [];
  const look = key => {
    if (key === "sent") return sent;
    if (key === "took") return took;
    const at = key.lastIndexOf("."), n = at < 0 ? self : find(key.slice(0, at)), what = key.slice(at + 1);
    if (what === "notified") return n.notified;
    if (["x", "y", "touch", "text"].includes(what)) return n.vals[what];
    if (what === "color") return [n.rgb.r, n.rgb.g, n.rgb.b];
    if (what === "alpha") return n.rgb.a;
    if (what === "frame") return [n.frame.x, n.frame.y, n.frame.w, n.frame.h];
    if (what === "enabled") return n.messages.OSC.map(m => m.enabled);
    return n[what];
  };
  const clear = n => { n.notified = []; n.children.forEach(clear); };
  const env = () => self.env || {};
  const seen = [];
  try {
    self.props.script = c.script;
    attach(self);
    for (const [kind, ...a] of c.steps) {
      if (kind === "expect") { const o = {}; for (const k of Object.keys(a[0])) o[k] = look(k); seen.push(o);
                              sent = []; took = []; clear(root); }
      else if (kind === "init") { if (env().init) env().init(); }
      else if (kind === "update") { if (env().update) env().update(); }
      else if (kind === "at") now = a[0];
      else if (kind === "set") self.set(a[0], a[1]);
      else if (kind === "turn") find(a[0]).set("x", a[1]);
      else if (kind === "notify") self.notify(a[0], a[1] === null ? undefined : a[1]);
      else if (kind === "osc") {
        const message = [a[0], a[1].map(v => ({type: typeof v === "string" ? "s" : "f", value: v}))];
        took.push(!!env().onReceiveOSC && env().onReceiveOSC(message) === true);
      } else throw new Error("no step " + kind);
      if (errors.length) throw new Error(errors.join("; "));
    }
  } catch (e) { seen.push({error: String(e && e.message || e)}); }
  return seen;
}
"""


def run(cases, html=None):
    """Each case's seen (Scene.run's), the page's ports run under Node; `html`, a page to run instead."""
    if NODE is None:
        pytest.skip("Node isn't installed")
    script = ("'use strict';\nconst SYNC = '/lumensynth/sync';\nlet now = 0, root = null, sent = [], errors = [];\n"
              "const getMillis = () => now;\nfunction sendOSC(address, ...args) { sent.push([address, args]); }\n"
              "console.error = (...a) => errors.push(a.map(String).join(' '));\nconsole.warn = console.error;\n"
              + port_code(page() if html is None else html) + HARNESS
              + "\nprocess.stdout.write(JSON.stringify(" + json.dumps(cases) + ".map(run)));\n")
    done = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)
