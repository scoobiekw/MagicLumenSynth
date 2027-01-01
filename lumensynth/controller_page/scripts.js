// ------------------------------------------------------------ the scripts: touchosc_export.py's Lua, ported
// Each port installs a script's global functions on the control's env, as the Lua chunk defines
// them, in the order its parts come in the control's script (a later part's function replaces an
// earlier one's, or chains it); `target` and the like are the chunk's globals, shared there too.
const B = {};

let lastHeard = new Map();          // lower-case address -> the host's last value (first argument) for it, any (#788)
let followed = new Set();           // lower-case crosspoint addresses a picture follows (#788)
// a THUMB property's tab block (served_layout.py): {key: picture}, a key an input number or
// "@<Matrix>:<its input>", a picture an instance id or "@<Matrix>:<output port>" (#788): the picture
// of the input that output routes now, from its crosspoint's feedback (the host sends it for this)
function thumbBlock(text) {
  const out = {};
  for (const w of String(text || "").split(/\s+/)) { const at = w.indexOf("="); if (at > 0) out[w.slice(0, at)] = w.slice(at + 1); }
  return out;
}
const crosspoint = (m, port) => lower(`/lumensynth/${m}/${port}`);     // host.PARAM_ADDRESS
function pictureIn(block, key) {   // the instance whose thumbnail shows `key`'s input now, or null
  let v = block[key];
  for (let hops = 0; v && v[0] === "@" && hops < 16; hops++) {   // a Matrix's output, maybe fed by another's
    const at = v.indexOf(":"), m = v.slice(1, at), a = crosspoint(m, v.slice(at + 1));
    followed.add(a);                                             // its reroutes redraw the pictures
    const n = tonum(lastHeard.get(a) ?? null);
    v = n ? block[`@${m}:${Math.round(n)}`] : null;
  }
  return v && v[0] !== "@" ? v : null;
}

B.CHOICE = (self, env, text) => {
  const MAX = +param(text, /local MAX = (\d+)/, 16);
  let kind = null, address = null, count = null, choices = [], addresses = [], counts = [], active = 1;
  let quiet = false, current = null, grid = false;
  const heard = {};
  function pictured() {             // a Bus router's inputs: each step's picture, the tab's block of THUMB (#768)
    if (kind !== "inputs") return;
    const block = thumbBlock(String(self.props.thumb || "").split("|")[active - 1]);
    self.pictures = choices.map(c => tonum(c) === null ? null : pictureIn(block, String(tonum(c))));
  }
  env.isQuiet = () => quiet;        // for SWITCH, whose Lua shares these with CHOICE's
  env.again = () => { if (current !== null) select(current); };
  env.forget = () => { current = null; };
  env.choice = () => choices[Math.floor(self.values.x)];
  env.picked = () => { current = choices[Math.floor(self.values.x)] ?? current; };
  self.repicture = pictured;        // a Matrix output it shows rerouted (#788)
  function parse() {
    const w = words(self.tag);
    kind = w[0]; choices = [];
    if (kind === "grid") { kind = "names"; grid = true; }
    addresses = split(w[1]); counts = [];
    let first = 2;
    if (kind === "inputs") { counts = split(w[2]); first = 3; }
    for (let i = first; i < w.length; i++) choices.push(w[i]);
    address = addresses[active - 1] ?? null; count = counts[active - 1] ?? null;
    if (address === "-") address = null;
    pictured();
  }
  function select(value) {
    let picked = null;
    choices.forEach((choice, i) => {
      const same = kind === "names" ? lower(choice) === lower(tostr(value)) : tonum(choice) === tonum(value);
      if (same) picked = i;
    });
    if (picked === null && grid) picked = -1;
    if (picked === null) return;
    quiet = true; self.values.x = picked; quiet = false;
  }
  function resize(n) {
    n = Math.max(1, Math.min(MAX, Math.floor(n)));
    choices = [];
    for (let i = 1; i <= n; i++) choices.push(String(i));
    quiet = true; self.steps = n; quiet = false;
    pictured();
    const down = self.orientation === 0 || self.orientation === 2;     // a column (the builder's Turn): its steps' names down it
    const x = down ? self.frame.y : self.frame.x, w = (down ? self.frame.h : self.frame.w) / n;
    for (let i = 1; i <= MAX; i++) {
      const label = self.parent.findByName(self.name + "_" + i);
      if (label) {
        label.visible = i <= n;
        if (i <= n && down) { label.frame.y = Math.floor(x + (i - 1) * w + 0.5); label.frame.h = Math.floor(w + 0.5); }
        else if (i <= n) { label.frame.x = Math.floor(x + (i - 1) * w + 0.5); label.frame.w = Math.floor(w + 0.5); }
      }
    }
    if (current !== null) select(current);
  }
  function relabel() {
    if (count === null) return;
    const got = heard[lower(count) + "/labels"];
    if (got === undefined && addresses.length < 2) return;
    for (let i = 1; i <= MAX; i++) {
      const label = self.parent.findByName(self.name + "_" + i);
      if (label) label.values.text = got !== undefined && got[i - 1] !== undefined ? got[i - 1] : String(i);
    }
  }
  function show(on) {
    self.visible = on;
    const l = self.parent.findByName(self.name + "_name");
    if (l) l.visible = on;
    const n = kind === "inputs" ? MAX : choices.length;
    for (let i = 1; i <= n; i++) {
      const key = kind === "inputs" ? String(i) : choices[i - 1];
      const s = self.parent.findByName(self.name + "_" + key);
      if (s) s.visible = on && (kind !== "inputs" || i <= choices.length);
    }
  }
  env.init = () => parse();
  function clearLines() {
    const row = self.name.replace(/_line\d+$/, "");
    for (let k = 1; k <= MAX; k++) {
      const line = self.parent.findByName(k === 1 ? row : row + "_line" + k);
      if (line && line.name !== self.name) line.notify("clear");
    }
  }
  env.onReceiveNotify = (key, value) => {
    if (key === "pick") { current = value; select(value); return; }
    if (key === "clear") { if (grid) { quiet = true; self.values.x = -1; quiet = false; } return; }
    if (key !== "target") return;
    const t = value[0], n = value[1];
    const msgs = self.messages.OSC, per = msgs.length / n;
    active = t;
    if (value[2] !== undefined) self.color = Color(value[2], value[3], value[4]);
    parse();
    msgs.forEach((m, i) => {
      const labels = kind === "inputs" && per === 3 && i % per === 2;
      m.enabled = labels || (address !== null && Math.floor(i / per) + 1 === t);
    });
    current = null;
    show(address !== null);
    relabel();
  };
  let sent = true;                      // whether this touch has sent its choice: a Program's lit step sends again, tapped
  env.onValueChanged = key => {
    if (key === "touch" && self.values.touch) sent = false;
    const again = key === "touch" && !self.values.touch && !sent;
    if ((key !== "x" && !again) || quiet) return;
    if (address === null) parse();
    if (address === null || (again && (kind !== "inputs" || !address.endsWith("/program")))) return;
    sent = true;
    const choice = choices[Math.floor(self.values.x)];
    if (choice === undefined) return;
    if (kind === "names") sendOSC(address, choice); else sendOSC(address, tonum(choice));
    if (grid) {
      clearLines();
      const bypass = self.parent.findByName(self.name.replace(/_line\d+$/, "") + "_bypass");
      if (bypass) bypass.notify("picked", choice);
    }
  };
  env.onReceiveOSC = message => {
    if (address === null) parse();
    const path = lower(message[0]), arg = message[1][0];
    if (count !== null && path === lower(count)) {
      if (arg !== undefined && tonum(arg.value) !== null) resize(tonum(arg.value));
      return true;
    }
    if (path.endsWith("/labels")) {
      heard[path] = message[1].map(a => tostr(a.value));
      relabel();
      return true;
    }
    if (address === null || path !== lower(address)) return false;
    if (arg === undefined) return true;
    current = arg.value;
    select(current);
    return true;
  };
};

B.SPARE = (self, env) => {            // the empty cell after a grid's last choice: picked, the line shows again what it did
  const pick = env.onValueChanged;
  let shown = self.values.x, back = false;                // a layout sent again keeps each control's value
  env.onValueChanged = key => {
    if (key === "x") {
      if (back) return;
      if (self.values.x >= 1) { back = true; self.values.x = shown; back = false; return; }
      shown = self.values.x;
    }
    pick(key);
  };
};

B.SWITCH = (self, env, text) => {     // a row that lets its card's Bypass go when a step is picked ("switches")
  const button = /local SWITCH = "([^"]*)"/.exec(text)[1];
  const pick = env.onValueChanged, told = env.onReceiveNotify, received = env.onReceiveOSC;
  let bypassed = false, own = false;
  const show = x => { own = true; self.values.x = x; own = false; };
  env.onReceiveNotify = (key, value) => {
    if (key === "clear") env.forget();
    if (key !== "switched") { told(key, value); return; }
    bypassed = value;
    if (bypassed) show(-1); else env.again();
  };
  env.onReceiveOSC = message => { const took = received(message); if (bypassed) show(-1); return took; };
  env.onValueChanged = key => {
    if (key !== "x" || own || env.isQuiet() || self.values.x < 0) return;
    pick(key);
    env.picked();
    if (!bypassed) return;
    bypassed = false;
    const b = self.parent.findByName(button) || root.findByName(button, true);
    if (b) b.values.x = 0;
  };
};

B.PICK = (self, env) => {             // a picker's line of choices: a pick shows on its button, letting go closes its panel
  const picking = env.onValueChanged;
  env.onValueChanged = key => {
    picking(key);
    if (key === "x" && self.values.x >= 0) {
      const picked = self.name.replace(/_line\d+$/, "") + "_picked";
      const l = self.parent.parent.findByName(picked) || root.findByName(picked, true);
      if (l) l.notify("picked", env.choice());
    } else if (key === "touch" && !self.values.touch) self.parent.visible = false;
  };
};

B.BUS = (self, env) => {              // a Bus router's Program or Preview row: a touch has the bar's page button follow it
  const busing = env.onValueChanged;
  env.onValueChanged = key => {
    busing(key);
    if (key !== "touch" || !self.values.touch) return;
    const bar = root.findByName("bar");
    if (bar) bar.notify("bus", self.name);
  };
};

B.PICKED = (self, env) => {           // what a picker is on, on its button
  let addresses = null, texts = null, active = 1, first = null;
  const heard = {};
  const parse = () => {
    if (texts !== null) return;
    const [head, ...lines] = self.tag.split("\n");
    addresses = head.split("|").map(lower);
    first = lines.length ? lower(lines[0].slice(0, lines[0].indexOf("="))) : null;
    texts = new Map(lines.map(l => [lower(l.slice(0, l.indexOf("="))), l.slice(l.indexOf("=") + 1)]));
  };
  const show = choice => {
    const t = choice === null || choice === undefined ? undefined : texts.get(lower(tostr(choice)));
    if (t !== undefined) self.values.text = t;
  };
  function retarget(value) {
    active = value[0];
    const address = addresses[active - 1], has = address !== undefined && address !== "-";
    const base = self.name.replace(/_picked$/, "");
    for (const suffix of ["_picker", "_name", "_picked", "_opens"]) {
      const part = self.parent.findByName(base + suffix);
      if (!part) continue;
      part.visible = has;
      if (suffix === "_picker" && value[2] !== undefined) part.color = Color(value[2], value[3], value[4]);
    }
    const panel = self.parent.findByName(base + "_picker_panel");
    if (panel) {
      panel.visible = false;
      for (const child of panel.children) child.notify("target", value);
    }
    if (!has) return;
    const bypass = self.parent.findByName(base + "_bypass");     // its "off" a button: none of the choices
    if (!bypass) show(heard[address]);
    else {
      if (heard[address] !== undefined) bypass.notify("fold", heard[address]);
      show(heard[address] ?? first);
    }
  }
  env.onReceiveNotify = (key, value) => {
    parse();
    if (key === "picked") {
      if (addresses[active - 1] !== undefined) heard[addresses[active - 1]] = value;
      show(value);
      const bypass = self.parent.findByName(self.name.replace(/_picked$/, "_bypass"));
      if (bypass) bypass.notify("picked", value);
    } else if (key === "target") retarget(value);
  };
  env.onReceiveOSC = message => {
    parse();
    const path = lower(message[0]);
    if (!addresses.includes(path)) return false;
    if (message[1][0] !== undefined && texts.has(lower(tostr(message[1][0].value)))) {
      heard[path] = message[1][0].value;
      if (addresses[active - 1] === path) show(heard[path]);
    }
    return true;
  };
};

B.SWITCHED = (self, env, text) => {   // that Bypass: it tells the row whether it is on
  const row = /local ROW = "([^"]*)"/.exec(text)[1], changed = env.onValueChanged;
  env.onValueChanged = key => {
    changed(key);
    if (key !== "x") return;
    let r = self.parent.findByName(row) || root.findByName(row, true);
    for (let line = 2; r; line++) {     // a picker's lines, each a row
      r.notify("switched", self.values.x > 0.5);
      r = r.parent.findByName(`${row}_line${line}`);
    }
  };
};

B.OFF = (self, env) => {
  let addresses = [], active = 1, address = null, row = null, first = null, quiet = false;
  const last = {};
  function parse() {
    const w = words(self.tag);
    addresses = split(w[1]);
    row = w[2] ?? null; first = w[3] ?? null;
    address = addresses[active - 1] ?? null;
    if (address === "-") address = null;
  }
  function lit(on) { quiet = true; self.values.x = on ? 1 : 0; quiet = false; }
  function eachLine(key, value) {
    const home = self.parent.findByName(row + "_picker_panel") || self.parent;     // a dropdown's: in its panel
    for (let k = 1; k <= 16; k++) {
      const line = home.findByName(k === 1 ? row : row + "_line" + k);
      if (line) line.notify(key, value);
    }
  }
  env.init = () => parse();
  env.onReceiveNotify = (key, value) => {
    if (row === null) parse();
    if (key === "picked") { if (address !== null) last[lower(address)] = value; lit(false); return; }
    if (key === "fold") { if (address !== null) last[lower(address)] = value; return; }     // the dropdown beside it shows it
    if (key !== "target") return;
    const t = value[0], n = value[1], msgs = self.messages.OSC, per = msgs.length / n;
    active = t;
    if (value[2] !== undefined) self.color = Color(value[2], value[3], value[4]);
    parse();
    msgs.forEach((m, i) => { m.enabled = address !== null && Math.floor(i / per) + 1 === t; });
    self.visible = address !== null;
    if (address === null) lit(false);       // no Mirror on this tab: nothing bypassed to show
    for (const suffix of ["_label", "_name"]) {
      const l = self.parent.findByName(self.name + suffix);
      if (l) l.visible = address !== null;
    }
    if (env.retargeted) env.retargeted();   // BYPASS's look again, after the recolour (#736)
  };
  env.onReceiveOSC = message => {
    if (row === null) parse();
    const path = lower(message[0]), arg = message[1][0];
    if (arg === undefined) return true;
    const v = tostr(arg.value), off = lower(v) === "off";
    if (!off) last[path] = v;
    if (address !== null && path === lower(address)) lit(off);
    return true;
  };
  env.onValueChanged = key => {
    if (key !== "x" || quiet) return;
    if (row === null) parse();
    if (address === null) return;
    if (self.values.x > 0.5) { sendOSC(address, "off"); eachLine("clear"); }
    else { const v = last[lower(address)] ?? first; sendOSC(address, v); eachLine("pick", v); }
  };
};

B.TARGET = (self, env) => {
  env.onReceiveNotify = (key, value) => {
    if (key !== "target") return;
    const t = value[0], n = value[1], msgs = self.messages.OSC;
    let own = msgs.length;
    if (env.remembered) own -= env.remembered();
    const per = own / n, has = self.tag.charAt(t - 1) === "1";
    for (let i = 0; i < own; i++) msgs[i].enabled = has && Math.floor(i / per) + 1 === t;
    if (value[2] !== undefined) self.color = Color(value[2], value[3], value[4]);
    env.target = t;
    self.visible = has;
    for (const suffix of ["_name", "_label"]) {
      const l = self.parent.findByName(self.name + suffix);
      if (l) l.visible = has;
    }
    if (env.retargeted) env.retargeted();
  };
};

B.MEMORY = (self, env) => {
  const memory = {};
  let where = null, listed = 0, resume = null;
  function learn() {
    where = {}; listed = 0;
    for (const word of words(self.tag)) {
      const m = /^(\w+)=(.+)$/.exec(word);
      if (!m) continue;
      let t = 0;
      for (const a of split(m[2])) {
        t++;
        if (a !== "-") { (where[lower(a)] = where[lower(a)] || []).push([m[1], t]); listed++; }
      }
    }
  }
  env.remembered = () => { if (where === null) learn(); return listed; };
  const keep = (t, v, value) => { (memory[t] = memory[t] || {})[v] = value; };
  env.onReceiveOSC = message => {
    if (where === null) learn();
    const places = where[lower(message[0])];
    if (places === undefined) return false;
    const arg = message[1][0];
    const downs = /ydown:(\d+)/.exec(self.tag || "");      // a Y the pad turns over (down_word)
    if (arg !== undefined) for (const [v, t] of places) keep(t, v, v === "y" && downs && downs[1][t - 1] === "1" ? 1 - arg.value : arg.value);
    return !places.some(([, t]) => t === (env.target || 1));
  };
  env.onValueChanged = key => {
    if (resume === null && (key === "x" || key === "y")) keep(env.target || 1, key, self.values[key]);
  };
  env.retargeted = () => {
    const kept = memory[env.target || 1];
    if (kept === undefined) return;
    const msgs = self.messages.OSC, own = msgs.length - env.remembered();
    resume = [];
    for (let i = 0; i < own; i++) resume.push(msgs[i].enabled);
    for (let i = 0; i < own; i++) msgs[i].enabled = false;
    for (const v in kept) self.values[v] = kept[v];
  };
  env.update = () => {
    if (resume === null) return;
    const msgs = self.messages.OSC;
    resume.forEach((on, i) => { msgs[i].enabled = on; });
    resume = null;
  };
};

B.DOUBLE_TAP = (self, env, text) => {
  const m = /local TAP, GAP, STILL = (\S+), (\S+), (\S+)/.exec(text) || [0, 250, 300, 0.03];
  const TAP = +m[1], GAP = +m[2], STILL = +m[3];
  let resets = null, vars = ["x"], down = null, tapped = null, landed = {}, moved = false;
  let rest = {}, prior = {}, restAt = -1000, before = {};
  function parse() {
    resets = [];
    const list = /reset:(\S+)/.exec(self.tag || "");
    if (!list) return;
    for (const entry of split(list[1])) {
      const addresses = entry === "-" ? [] : entry.split(",").filter(Boolean);
      if (addresses.length > 1) vars = ["x", "y"];
      resets.push(addresses);
    }
  }
  function reset() {
    if (resets === null) parse();
    const msgs = self.messages.OSC;
    for (let i = 0; i < resets.length; i++) {
      const addresses = resets[i], first = msgs[i * vars.length];
      if (addresses.length > 0 && first !== undefined && first.enabled) {
        const downs = /ydown:(\d+)/.exec(self.tag || "");  // a Y the pad turns over (down_word)
        addresses.forEach((address, j) => {
          const v = before[vars[j]];
          if (v !== undefined) sendOSC(address + "/norm", vars[j] === "y" && downs && downs[1][i] === "1" ? 1 - v : v);
        });
        for (const address of addresses) sendOSC(address + "/reset");
        return;
      }
    }
  }
  function touched(on) {
    const now = getMillis();
    if (on) {
      if (tapped === null || now - tapped > GAP) {
        tapped = null;
        const was = now - restAt < 40 ? prior : rest;
        before = Object.assign({}, was);
      }
      down = now; landed = {}; moved = false;
      return;
    }
    const tap = down !== null && now - down <= TAP && !moved;
    down = null;
    for (const k of vars) rest[k] = self.values[k];
    restAt = -1000;
    if (!tap) tapped = null;
    else if (tapped === null) tapped = now;
    else { tapped = null; reset(); }
  }
  const chained = env.onValueChanged;
  env.onValueChanged = key => {
    if (chained) chained(key);
    if (resets === null) parse();
    if (key === "touch") touched(self.values.touch);
    else if (key === "x" || key === "y") {
      const v = self.values[key];
      if (down !== null) {
        if (landed[key] === undefined) landed[key] = v;
        else if (Math.abs(v - landed[key]) > STILL) moved = true;
      } else { prior[key] = rest[key]; rest[key] = v; restAt = getMillis(); }
    }
  };
};

B.TAB = (self, env) => {
  const MEMORY = "tab_memory";
  let tabs = [], reshow = false;
  function parse() {
    tabs = [];
    for (const word of words(self.tag)) {
      const m = /^([^:]+):(\d+):(\d+):([0-9a-fA-F]{6})$/.exec(word);
      if (!m) continue;
      const c = [0, 1, 2].map(i => parseInt(m[4].substr(2 * i, 2), 16) / 255);
      tabs.push([m[1], +m[2], +m[3], c]);
    }
  }
  env.init = () => { parse(); reshow = true; };
  function noted() {
    const mem = root.findByName(MEMORY);
    if (!mem) return null;
    for (const m of String(mem.values.text).matchAll(/(\S+):(\d+)/g)) if (m[1] === self.name) return +m[2];
    return null;
  }
  function note(step) {
    const mem = root.findByName(MEMORY);
    if (!mem) return;
    const kept = [];
    for (const m of String(mem.values.text).matchAll(/(\S+):(\d+)/g)) if (m[1] !== self.name) kept.push(m[1] + ":" + m[2]);
    kept.push(self.name + ":" + step);
    mem.values.text = kept.join(" ");
  }
  env.update = () => {
    if (!reshow) return;
    reshow = false;
    if (!tabs.length) parse();
    const step = noted();
    if (step !== null && step < tabs.length && step !== Math.floor(self.values.x)) self.values.x = step;
    else env.onValueChanged("x");
  };
  env.onReceiveNotify = key => { if (key === "resync") env.onValueChanged("x"); };
  env.onValueChanged = key => {
    if (key !== "x") return;
    if (!tabs.length) parse();
    const tab = tabs[Math.floor(self.values.x)];
    if (tab === undefined) return;
    if (!reshow) note(Math.floor(self.values.x));
    const c = tab[3];
    self.color = Color(c[0], c[1], c[2]);
    const shown = new Map();
    for (const t of tabs) shown.set(t[0], false);
    shown.set(tab[0], true);
    for (const [name, on] of shown) { const page = root.findByName(name, true); if (page) page.visible = on; }
    const page = root.findByName(tab[0], true);
    if (page && (page.tag || "") === "") {
      const inner = page.findByName("tabs") || page.findByName("setup_tabs") || page.findByName(page.name + "_tabs");
      if (inner) { inner.notify("resync"); return; }
    }
    if (tab[2] > 1 && page) for (const child of page.children) child.notify("target", [tab[1], tab[2], c[0], c[1], c[2]]);
    const parts = page ? split(page.tag || "") : [];
    const part = parts[Math.min(tab[1], parts.length) - 1] || "";
    sendOSC(SYNC, ...(part.match(/[\w]+/g) || []));
  };
};

B.CARD = (self, env) => {          // a module's card (#727): the tab's colour, as opaque as it was
  env.onReceiveNotify = (key, value) => {
    if (key !== "target" || value[2] === undefined) return;
    self.color = Color(value[2], value[3], value[4], self.color.a);
  };
};

B.BYPASS = (self, env, text) => {   // a module's Bypass (#727): shown by more than colour, after the button's other scripts
  const m = /local CARD = \{\{"_card", (\S+), (\S+)\}, \{"_card_edge", (\S+), (\S+)\}\}/.exec(text) || [0, 0.13, 0.05, 0.5, 0.25];
  const CARD = [["_card", +m[1], +m[2]], ["_card_edge", +m[3], +m[4]]];
  const beforeChanged = env.onValueChanged, beforeRetargeted = env.retargeted;
  function show() {
    const on = self.values.x > 0.5, c = self.color;
    self.color = Color(c.r, c.g, c.b, on ? 0 : 1);
    const l = self.parent.findByName(self.name + "_label");
    if (l) { l.values.text = on ? "Bypassed" : "Bypass"; l.outline = on; }
    const own = self.parent.findByName(self.name + "_name");     // a dropdown's label, itself the Bypass
    if (own) own.outline = on;
    for (const [suffix, off, dim] of CARD) {
      const b = self.parent.findByName(self.name + suffix);
      if (b) { const k = b.color; b.color = Color(k.r, k.g, k.b, on ? dim : off); }
    }
    for (const part of ["_card_shade", "_card_hatch"]) {         // and its hatch (#736)
      const b = self.parent.findByName(self.name + part);
      if (b) b.visible = on;
    }
  }
  env.init = () => show();
  env.onValueChanged = key => { if (beforeChanged) beforeChanged(key); if (key === "x") show(); };
  env.retargeted = () => { if (beforeRetargeted) beforeRetargeted(); show(); };
};

B.MENU = (self, env) => {           // a top bar's button or a menu's tile (#727)
  function close(except) {
    for (const c of root.children) if (c.name.startsWith("menu_") && c.name !== except) c.visible = false;
  }
  env.onValueChanged = key => {
    if (key !== "x" || self.values.x < 0.5) return;
    const open = param(self.tag, /open:(\S+)/, null);
    if (open !== null) {
      close(open);
      const menu = root.findByName(open), over = root.findByName("bar");
      if (over) over.notify("close");
      if (menu) menu.visible = !menu.visible;
      return;
    }
    close(null);
    const go = /go:(\d+)(\S*)/.exec(self.tag), bar = root.findByName("bar");
    if (bar && (go || self.tag === "pop")) bar.notify(go ? "close" : "pop");
    if (!go) return;
    const inner = /^:([^:]+):(\d+)$/.exec(go[2]);
    if (inner) { const row = root.findByName(inner[1], true); if (row) row.values.x = +inner[2]; }
    const master = root.findByName("master");
    if (master) master.values.x = +go[1];
  };
};

B.BAR = (self, env, text) => {      // the top bar (#727): lights the item whose page shows, and that page's own tab
  const DIM = +param(text, /local DIM = (\S+)/, 0.5);
  let pages = [], master = null, shown = null, buses = new Map(), followed = null, back = null;
  let tabs = null, at = null, bus = null, program = null, preview = null, was = null, told = null;
  let pops = new Map(), popped = null, home = null, placed = null;
  function parse() {
    pages = []; buses = new Map();
    const box = self.findByName("bar_tab_box");
    for (const l of lines((box && box.tag) || "")) { const w = words(l); if (w[0] === "bus" && w.length > 4) buses.set(w[1], w.slice(1)); if (w[0] === "pop") pops.set(w[1], [...w.slice(2, 5).map(Number), ...w.slice(5)]); }
    for (const line of lines(self.tag)) {
      const m = /^(\S+) (\S+) ([0-9a-fA-F]{6}) (.*)$/.exec(line);
      if (m && m[2] === "perform" && back === null) back = m[1];
      if (m) pages.push([m[1], m[2], [0, 1, 2].map(i => parseInt(m[3].substr(2 * i, 2), 16) / 255), m[4]]);
    }
  }
  function current() {
    const step = String(Math.floor(master.values.x));
    for (const page of pages) {
      const go = page[0];
      if (go === step) return page;
      const row = go.startsWith(step + ":") ? go.split(":")[1] : null;
      if (row !== null) {
        const inner = root.findByName(row, true);
        if (inner && go === `${step}:${row}:${Math.floor(inner.values.x)}`) return page;
      }
    }
    return null;
  }
  const picked = (row, step) => (/^([^:]+:\d+)/.exec(words(row.tag)[step + 1] || "") || [null, null])[1];    // "<page>:<t>"
  const show = (name, on) => { const n = root.findByName(name, true); if (n) n.visible = on; };
  let mine = [], picks = [], kept = new Set();     // the popped page's controls; its source buttons; those of them it showed
  let opened = [];                   // the panels opened since they were last closed: a panel, or its button
  function dismiss() {
    for (const name of opened) {
      const n = root.findByName(name, true);
      if (!n) continue;
      if (name.endsWith("_panel")) n.visible = false; else n.notify("close");
    }
    opened = [];
  }
  function place() {                 // the page popped out, its controls under the bar; false: they need more room than there is
    for (const c of picks) if (c.visible) { kept.add(c); c.visible = false; }
    let open = null, from = null, to = null, [top, foot, most] = pops.get(popped.name);
    for (const c of mine) {
      if (!c.visible) continue;
      if (/_popout\d+$|_picker_panel$/.test(c.name)) open = c;
      else if (c.frame.h > 1) { from = Math.min(from ?? c.frame.y, c.frame.y); to = Math.max(to ?? c.frame.y, c.frame.y + c.frame.h); }
    }
    let y = top - (from ?? 0);
    if (open) {
      const tall = open.frame.y + open.frame.h;
      y = /_picker_panel$/.test(open.name) ? foot - tall : home[0]; foot = y + tall;
    } else if (to !== null) {
      foot = Math.max(foot, y + to);
      if (foot > most) return false;
    }
    if (placed === `${y} ${foot}`) return true;
    placed = `${y} ${foot}`;
    popped.frame.y = y; popped.frame.h = foot - y;
    const back = root.findByName("pop_back", true);
    if (back) for (const n of [back, ...back.children]) n.frame.h = foot - back.frame.y;
    return true;
  }
  const cut = (group, on) => { if (group.el) group.el.style.clipPath = on ? "inset(0)" : ""; };     // as TouchOSC cuts every group
  function shut(hide) {
    if (!popped) return;
    popped.frame.y = home[0]; popped.frame.h = home[1];
    cut(popped, false);
    for (const c of kept) c.visible = true;
    if (hide) popped.visible = false;
    popped = home = placed = told = null;
    mine = []; picks = []; kept = new Set();
    show("pop_back", false); show("bar_pop_back", false);
  }
  function pop(page, want) {         // opens a tab of a source's page over Perform, or points the page open at it; false: no room
    const [name, t] = want.split(":"), group = root.findByName(name, true);
    if (!group) return true;
    if (popped !== group) {
      shut(true);
      popped = group; home = [group.frame.y, group.frame.h];
      const starts = pops.get(name).slice(3);
      for (const c of group.children) (starts.some(s => c.name.startsWith(s)) ? picks : mine).push(c);
    }
    const n = +(words(master.tag)[+page[0] + 1].split(":")[2]);
    for (const c of group.children) c.notify("target", [+t, n, page[2][0], page[2][1], page[2][2]]);
    if (!place()) { shut(true); return false; }
    const parts = split(group.tag || "");
    sendOSC(SYNC, ...((parts[Math.min(+t, parts.length) - 1] || "").match(/[\w]+/g) || []));
    cut(group, true); show("pop_back", true); show("bar_pop_back", true);
    group.visible = true;
    return true;
  }
  function source() {                // the page of the source the picked tab's Bus router has on the bus followed
    const perform = root.findByName("perform");
    if (!perform || !perform.visible) return [null, false];
    if (!tabs) tabs = perform.findByName("tabs");
    if (!tabs) return [null, false];
    if (tabs.values.x !== at) {
      at = tabs.values.x; bus = program = preview = was = followed = null;
      const word = picked(tabs, Math.floor(at)), [page, t] = (word || ":").split(":");
      if (word) bus = buses.get(`${page.replace(/_t\d+$/, "")}:${t}`) || null;
      const group = bus && root.findByName(page, true);
      if (group) {
        program = group.findByName(bus[1], true); preview = group.findByName(bus[2], true);
        was = program ? program.values.x : null;
      }
    }
    if (!bus) return [null, false];
    if (program && program.values.x !== was) { was = program.values.x; followed = null; }
    const by = !!preview && followed === bus[2] && !(program && preview.values.x === program.values.x), row = by ? preview : program;
    const want = row && row.values.x >= 0 ? bus[Math.floor(row.values.x) + 3] : undefined;
    if (want === undefined || want === "-") return [null, false];
    const page = pages.find(p => /^\d+$/.test(p[0]) && picked(master, +p[0]) === want);
    return page ? [page, by, want] : [null, false];
  }
  function follow(box, button, label) {
    const on = at, [page, by, want] = source();
    if (at !== on) { dismiss(); shut(true); }     // another tab picked: that tab's own page
    if (popped && !place()) shut(true);
    const now = page ? page[0] + (by ? " preview" : "") : "";
    if (now === told) return;
    const first = told === null;
    told = now;
    if (popped && !page) { shut(true); told = now; } else if (popped && !first) { pop(page, want); told = now; }
    if (page) {
      box.color = Color(page[2][0], page[2][1], page[2][2], popped ? 1 : DIM);
      label.values.text = page[3] + (by ? " (Preview)" : "");
      button.tag = pops.has(want.split(":")[0]) ? "pop" : "go:" + page[0];
    }
    box.visible = button.visible = label.visible = !!page;
  }
  env.init = () => parse();
  env.onReceiveNotify = (key, value) => {
    if (key === "bus") followed = value;
    if (key === "opened") opened.push(value);
    if (key === "close" || key === "pop") dismiss();
    if (key === "close" || (key === "pop" && popped)) shut(true);
    else if (key === "pop" && master) {
      const [page, , want] = source();
      if (page && pops.has(want.split(":")[0])) { if (!pop(page, want)) master.values.x = +page[0]; told = null; }
    }
  };
  env.update = () => {
    if (!master) master = root.findByName("master");
    if (!master) return;
    const page = current();
    if (page === null) return;
    const box = self.findByName("bar_tab_box"), button = self.findByName("bar_tab"), label = self.findByName("bar_tab_label");
    if (page === shown) {
      if (buses.size && page[1] === "perform" && box && button && label) follow(box, button, label);
      return;
    }
    dismiss();
    shut(false);                     // the pager has shown and hidden the pages itself
    shown = page; told = null;
    for (const kid of self.children) {
      const item = param(kid.name, /^bar_(.+)_box$/, null);
      if (item !== null && item !== "tab") { const c = kid.color; kid.color = Color(c.r, c.g, c.b, item === page[1] ? 1 : DIM); }
    }
    if (!box || !button || !label) return;
    if (page[1] === "perform") back = page[0];
    if (page[1] === "perform" && buses.size) return follow(box, button, label);
    if (page[1] === "perform") { const c = box.color; box.color = Color(c.r, c.g, c.b, DIM); return; }
    box.color = Color(page[2][0], page[2][1], page[2][2], 1);
    label.values.text = page[3];
    button.tag = "go:" + (buses.size && back !== null ? back : page[0]);
    box.visible = button.visible = label.visible = true;
  };
};

B.ROOT = (self, env) => {
  let opened = 0, asked = false;
  env.init = () => { opened = getMillis(); sendOSC(SYNC); };
  env.update = () => { if (!asked && getMillis() - opened > 1000) { asked = true; sendOSC(SYNC); } };
};

B.ARMED = (self, env) => {
  let base = null, armed = false;
  env.init = () => { base = self.color; };
  env.onReceiveOSC = message => {
    const path = message[0], args = message[1];
    if (path.endsWith("/pending")) {
      armed = args[0] !== undefined && tonum(args[0].value) === 1;
      if (!armed) self.color = base;
      return true;
    }
  };
  env.update = () => {
    if (armed) self.color = Math.floor(getMillis() / 300) % 2 === 0 ? Color(1, 1, 1) : base;
  };
  env.retargeted = () => { armed = false; base = self.color; };
};

B.LABEL = (self, env) => {
  let rows = null, active = 1, exported = null;
  const names = {};
  const parse = () => { rows = String(self.tag).split("\n").map(line => line.split("\t")); };
  function shorten(text, cut) {
    const n = cut.length;
    if (n > 0 && text.length > n && lower(text.substr(0, n)) === lower(cut)) {
      text = text.substr(n);
      return upper(text.charAt(0)) + text.substr(1);
    }
    return text;
  }
  function show() {
    if (rows === null) parse();
    const f = rows[active - 1];
    if (f === undefined || f.length < 5) { if (exported !== null) self.values.text = exported; return; }
    const parts = [];
    for (let i = 1; i <= f.length - 4; i += 4) {
      const now = names[lower(f[i])];
      parts.push(now === undefined || now === f[i + 1] ? f[i + 3] : shorten(now, f[i + 2]));
    }
    self.values.text = f[0] + parts.join(" / ");
  }
  env.init = () => { parse(); exported = self.values.text; };
  env.onReceiveNotify = (key, value) => { if (key !== "target") return; active = value[0]; show(); };
  env.onReceiveOSC = message => {
    const arg = message[1][0];
    if (arg !== undefined) { names[lower(message[0])] = tostr(arg.value); show(); }
    return true;
  };
};

B.LIT = (self, env) => {
  let base = null;
  env.init = () => { base = self.color; };
  env.onReceiveOSC = message => {
    const path = message[0], args = message[1];
    if (path !== "/lumensynth/blackout") return;
    self.color = args[0] !== undefined && tonum(args[0].value) === 1 ? Color(0.85, 0.12, 0.12) : base;
    return true;
  };
};

// a hold: its ring (<button>_ring) fills, then it sends; let go sooner and it sends nothing
function holding(self, env, hold, sendIt) {
  let ring = null, pressed = null, sent = false;
  const fill = v => { if (ring) ring.values.x = v; };
  return {
    start() { ring = self.parent.findByName(self.name + "_ring"); fill(0); },
    press() { pressed = getMillis(); sent = false; },
    release() { pressed = null; fill(0); },
    update() {
      if (pressed === null || sent) return;
      const t = (getMillis() - pressed) / (hold() * 1000);
      if (t >= 1) { sent = true; fill(1); sendIt(); } else fill(t);
    },
  };
}

B.CROSSPOINT = (self, env, text) => {
  const CONFIRM = param(text, /sendOSC\(address, input, "([^"]+)"\)/, "confirm");
  let address = null, input = null, hold = 0, base = null;
  const parse = () => { const w = words(self.tag); address = w[0] ?? null; input = tonum(w[1]); hold = tonum(w[2]) || 0; };
  const h = holding(self, env, () => hold, () => sendOSC(address, input, CONFIRM));
  env.init = () => { parse(); base = self.color; h.start(); };
  env.onValueChanged = key => {
    if (key !== "x") return;
    if (address === null) parse();
    if (self.values.x > 0) { if (hold <= 0) sendOSC(address, input); else h.press(); }
    else h.release();
  };
  env.update = () => h.update();
  env.onReceiveOSC = message => {
    if (address === null) parse();
    const path = lower(message[0]);
    if (path === lower(address.replace(/\/[^/]*$/, "") + "/inputs/labels")) {
      const arg = message[1][input - 1], label = self.parent.findByName(self.name + "_label");
      if (arg !== undefined && label) label.values.text = tostr(arg.value);
      return true;
    }
    if (path !== lower(address)) return false;
    const arg = message[1][0];
    self.color = arg !== undefined && tonum(arg.value) === input ? Color(1, 1, 1) : base;
    return true;
  };
};

B.SALVO = (self, env) => {
  let load = null, loaded = null, hold = 0, name = null, base = null;
  function parse() {
    const at = self.tag.indexOf("\n");
    const first = at < 0 ? null : self.tag.slice(0, at), rest = at < 0 ? null : self.tag.slice(at + 1);
    const w = words(first || "");
    load = w[0] ?? null; loaded = w[1] ?? null; hold = tonum(w[2]) || 0; name = rest ?? "";
  }
  const h = holding(self, env, () => hold, () => sendOSC(load, name));
  env.init = () => { parse(); base = self.color; h.start(); };
  env.onValueChanged = key => {
    if (key !== "x") return;
    if (load === null) parse();
    if (self.values.x > 0) { if (hold <= 0) sendOSC(load, name); else h.press(); }
    else h.release();
  };
  env.update = () => h.update();
  env.onReceiveOSC = message => {
    if (load === null) parse();
    if (lower(message[0]) !== lower(loaded)) return false;
    const arg = message[1][0];
    self.color = arg !== undefined && tostr(arg.value) === name ? Color(1, 1, 1) : base;
    return true;
  };
};

function nestButton(back) {
  return (self, env, text) => {
    const CONFIRM = param(text, /sendOSC\(addresses\[active\], input, "([^"]+)"\)/, "confirm");
    const rgb = param(text, /local EMPTY = Color\(([^)]*)\)/, "0.22, 0.22, 0.24").split(",").map(Number);
    const EMPTY = Color(rgb[0], rgb[1], rgb[2]);
    const HOLD = +param(text, /local HOLD = (\S+)/, 0.6);
    let addresses = [], inputs = [], holds = [], input = null;
    const loops = {}, offers = {};
    let looping = {}, offering = {}, place = null, own = null, row = {}, givenNames = {};
    let active = 1, base = null, ring = null, mark = null, pressed = null, sent = false;
    let labels = null, names = null, exported = true, routed = null, pictures = {};
    function current() {
      const given = tonum(inputs[active - 1] ?? inputs[0]);
      const offered = offers[active];
      if (offered === undefined || (place === null && own === null)) return given;
      if (place === null) return offered.includes(own) ? own : 0;
      return offered.filter(n => !row[n])[place - 1] ?? 0;
    }
    function parse() {
      const at = self.tag.indexOf("\n");
      const first = at < 0 ? self.tag : self.tag.slice(0, at), rest = at < 0 ? "" : self.tag.slice(at + 1);
      const w = words(first);
      addresses = split(w[0]); inputs = split(w[1]); holds = split(w[2]);
      givenNames = {};
      for (const m of rest.matchAll(/(\d+)=([^\n]*)/g)) givenNames[+m[1]] = m[2];
      const c = /^([^,]+),([^,]+),([^,]+)$/.exec(w[3] || "");
      if (c) base = Color(tonum(c[1]), tonum(c[2]), tonum(c[3]));
      if (addresses[0] !== undefined) labels = lower(addresses[0].replace(/\/[^/]*$/, "") + "/inputs/labels");
      looping = {}; offering = {};
      addresses.forEach((a, i) => { looping[lower(a + "/loops")] = i + 1; offering[lower(a + "/offered")] = i + 1; });
      place = null; row = {};
      const r = /^row:(\d+)$/.exec(w[4] || "");
      own = r ? +r[1] : null;
      const k = /^(\d+):([\d,]*)$/.exec(w[4] || "");
      if (k) { place = +k[1]; for (const n of k[2].match(/\d+/g) || []) row[+n] = true; }
      pictures = thumbBlock(self.props.thumb);    // THUMB (served_layout.py): "<input>=<picture> ..."
      input = current();
    }
    function wired() {
      if (input === null || input < 1) return false;
      if (names === null) {
        if (Object.keys(givenNames).length === 0) return exported;
        return givenNames[input] !== undefined;
      }
      const t = names[input - 1];
      return t !== undefined && t !== String(input);
    }
    function hold() {
      if (!wired()) return 0;
      const fed = loops[active];
      if (fed !== undefined) return fed[input] ? HOLD : 0;
      return tonum(holds[active - 1] ?? holds[0]) || 0;
    }
    const fill = v => { if (ring) ring.values.x = v; };
    function marked() {
      const on = hold() > 0;
      if (ring) ring.visible = on;
      if (mark) mark.visible = on;
    }
    function show() {
      const on = wired();
      self.interactive = on;
      if (!on) { pressed = null; fill(0); self.color = EMPTY; }
      else self.color = routed === input ? Color(1, 1, 1) : base;
      self.picture = on ? pictureIn(pictures, String(input)) : null;
      const label = self.parent.findByName(self.name + "_label");
      const known = names !== null ? names : givenNames;
      if (label && Object.keys(known).length) {
        const t = names !== null ? names[input - 1] : givenNames[input];
        label.values.text = on && t !== undefined ? t : "";
      }
      marked();
    }
    env.init = () => {
      exported = self.interactive !== false;
      base = self.color;
      parse();
      ring = self.parent.findByName(self.name + "_ring");
      mark = self.parent.findByName(self.name + "_loop");
      fill(0);
      marked();
    };
    env.onReceiveNotify = (key, value) => {
      if (key !== "target") return;
      if (input === null) parse();
      active = value[0];
      input = current();
      const msgs = self.messages.OSC;
      for (let i = 0; i < Math.min(addresses.length, msgs.length); i++) msgs[i].enabled = i + 1 === active;
      pressed = null; routed = null;
      fill(0);
      if (value[2] !== undefined) base = Color(value[2], value[3], value[4]);
      show();
    };
    env.onValueChanged = key => {
      if (key !== "x") return;
      if (input === null) parse();
      if (!wired()) return;
      if (self.values.x > 0) {
        if (hold() <= 0) { sendOSC(addresses[active - 1], input); if (back) self.parent.notify("back"); }
        else { pressed = getMillis(); sent = false; }
      } else { pressed = null; fill(0); }
    };
    env.update = () => {
      if (pressed === null || sent) return;
      const t = (getMillis() - pressed) / (hold() * 1000);
      if (t >= 1) {
        sent = true; fill(1);
        sendOSC(addresses[active - 1], input, CONFIRM);
        if (back) self.parent.notify("back");
      } else fill(t);
    };
    const numbers = args => args.map(a => tonum(a.value)).filter(n => n !== null).map(round);
    env.onReceiveOSC = message => {
      if (input === null) parse();
      const path = lower(message[0]);
      if (path === labels) {
        names = message[1].map(a => tostr(a.value));
        input = current(); show();
        return true;
      }
      const f = offering[path];
      if (f !== undefined) {
        offers[f] = numbers(message[1]);
        if (f === active) { input = current(); show(); }
        return true;
      }
      const t = looping[path];
      if (t !== undefined) {
        loops[t] = Object.fromEntries(numbers(message[1]).map(n => [n, true]));
        if (t === active) show();
        return true;
      }
      const address = addresses[active - 1];
      if (address === undefined || path !== lower(address)) return false;
      const arg = message[1][0];
      routed = arg !== undefined && tonum(arg.value) !== null ? round(tonum(arg.value)) : null;
      show();
      return true;
    };
    self.repicture = () => { if (input !== null) show(); };    // a Matrix output it shows rerouted (#788)
  };
}
B.NEST_BUTTON = nestButton(false);
B.XY_SOURCE = nestButton(true);

B.NEST_FADER = (self, env) => {
  let crosspoints = [], inputs = [], names = {}, frames = {}, active = 1, asks = false;
  const routed = {};
  function parse() {
    crosspoints = []; inputs = []; names = {}; frames = {};
    lines(self.tag).forEach((line, k) => {
      if (k === 0) {
        const w = words(line);
        if (w[0] === "sync") { asks = true; w.shift(); }
        w.forEach((word, i) => {
          const m = /^(.*?)=(\d+)$/.exec(word);
          if (m) { word = m[1]; routed[i + 1] = +m[2]; }
          crosspoints[i] = word;
        });
      } else {
        const m = /^(\d+)=(.*)$/.exec(line);
        if (m) { inputs.push(+m[1]); names[+m[1]] = m[2]; }
        const a = /^at (\d+)=(\S+) (\S+) (\S+) (\S+)$/.exec(line);
        if (a) frames[+a[1]] = [+a[2], +a[3], +a[4], +a[5]];
      }
    });
  }
  const nameSize = n => n <= 6 ? 15 : n <= 9 ? 12 : n <= 12 ? 10 : 9;
  function show(n) {
    const msgs = self.messages.OSC, per = Math.floor((msgs.length - crosspoints.length) / Math.max(1, inputs.length));
    let at = null;
    inputs.forEach((input, i) => {
      for (let j = 0; j < per; j++) msgs[i * per + j].enabled = input === n;
      if (input === n) at = i;
    });
    self.visible = at !== null;
    const f = frames[n];
    if (f) { self.frame.x = f[0]; self.frame.y = f[1]; self.frame.w = f[2]; self.frame.h = f[3]; }
    const l = self.parent.findByName(self.name + "_name");
    if (l) {
      l.visible = at !== null;
      if (f) { l.frame.x = f[0]; l.frame.w = f[2]; }
      if (at !== null) { l.values.text = names[n]; l.textSize = nameSize([...names[n]].length); }
    }
  }
  env.init = () => parse();
  env.onReceiveNotify = (key, value) => {
    if (key !== "target") return;
    if (!crosspoints.length) parse();
    active = value[0];
    if (value[2] !== undefined) self.color = Color(value[2], value[3], value[4]);
    show(routed[active]);
  };
  env.onReceiveOSC = message => {
    if (!crosspoints.length) parse();
    const path = lower(message[0]);
    for (let t = 1; t <= crosspoints.length; t++) {
      if (path !== lower(crosspoints[t - 1])) continue;
      const arg = message[1][0];
      if (arg !== undefined && tonum(arg.value) !== null) {
        const n = round(tonum(arg.value)), was = routed[t];
        routed[t] = n;
        if (t === active && n !== was) { show(n); if (asks) sendOSC(SYNC); }
      }
      return true;
    }
    return false;
  };
};

B.PRESET = (self, env, text) => {
  const HOLD = +param(text, /local HOLD = (\S+)/, 0.6);
  let crosspoints = [], cameras = {}, frames = {}, active = 1, preset = 1, camera = null, pressed = null, sent = false;
  const routed = {};
  function parse() {
    crosspoints = []; cameras = {}; frames = {};
    lines(self.tag).forEach((line, k) => {
      if (k === 0) {
        for (const w of words(line)) {
          const m = /^(.*?)=(\d+)$/.exec(w);
          if (m) { crosspoints.push(m[1]); routed[crosspoints.length] = +m[2]; }
        }
      } else {
        const c = /^(\d+)=(\S+)$/.exec(line);
        if (c) cameras[+c[1]] = c[2];
        const a = /^at (\d+)=(\S+) (\S+) (\S+) (\S+)$/.exec(line);
        if (a) frames[+a[1]] = [+a[2], +a[3], +a[4], +a[5]];
        const p = /^preset (\d+)$/.exec(line);
        if (p) preset = +p[1];
      }
    });
  }
  const part = suffix => self.parent.findByName(self.name + suffix);
  const fill = v => { const ring = part("_ring"); if (ring) ring.values.x = v; };
  const place = (c, x, y, w, h) => { c.frame.x = x; c.frame.y = y; c.frame.w = w; c.frame.h = h; };
  function show() {
    const r = routed[active] ?? -1;
    camera = cameras[r] ?? null;
    self.visible = camera !== null;
    const f = frames[r];
    if (f) place(self, ...f);
    for (const suffix of ["_ring", "_label"]) {
      const p = part(suffix);
      if (!p) continue;
      p.visible = camera !== null;
      if (f && suffix === "_label") place(p, ...f);
      if (f && suffix === "_ring") {
        const side = Math.max(8, Math.min(f[2], f[3]) - 8);
        place(p, f[0] + Math.floor((f[2] - side) / 2), f[1] + Math.floor((f[3] - side) / 2), side, side);
      }
    }
  }
  env.init = () => { parse(); fill(0); };
  env.onReceiveNotify = (key, value) => {
    if (key !== "target") return;
    if (!crosspoints.length) parse();
    active = value[0];
    if (value[2] !== undefined) self.color = Color(value[2], value[3], value[4]);
    show();
  };
  env.onReceiveOSC = message => {
    if (!crosspoints.length) parse();
    const path = lower(message[0]);
    for (let t = 1; t <= crosspoints.length; t++) {
      if (path !== lower(crosspoints[t - 1])) continue;
      const arg = message[1][0];
      if (arg !== undefined && tonum(arg.value) !== null) { routed[t] = round(tonum(arg.value)); if (t === active) show(); }
      return true;
    }
    return false;
  };
  env.onValueChanged = key => {
    if (key !== "x") return;
    if (!crosspoints.length) parse();
    if (self.values.x > 0) { pressed = getMillis(); sent = false; }
    else {
      if (pressed !== null && !sent && camera !== null) sendOSC(camera + "/recall", preset);
      pressed = null; fill(0);
    }
  };
  env.update = () => {
    if (pressed === null || sent) return;
    const t = (getMillis() - pressed) / (HOLD * 1000);
    if (t >= 1) { sent = true; fill(1); if (camera !== null) sendOSC(camera + "/store", preset); } else fill(t);
  };
};

B.JOYSTICK = (self, env, text) => {
  const DEAD = +param(text, /local DEAD = (\S+)/, 0.12);
  let sticks = null, held = false, driving = null;
  function parseSticks() {
    sticks = [];
    const list = /joystick:(\S+)/.exec(self.tag || "");
    if (!list) return;
    for (const entry of split(list[1])) sticks.push(entry === "-" ? [] : entry.split(",").filter(Boolean));
  }
  function stick() {
    if (sticks === null) parseSticks();
    const msgs = self.messages.OSC;
    for (let i = 0; i < sticks.length; i++) {
      const m = msgs[i * 2];
      if (sticks[i].length === 4 && m !== undefined && m.enabled) return sticks[i];
    }
    return null;
  }
  function shaped(v) {
    const s = v * 2 - 1;
    let m = Math.abs(s);
    if (m <= DEAD) return 0;
    m = (m - DEAD) / (1 - DEAD);
    m = Math.min(m * m, 1);
    return s < 0 ? -m : m;
  }
  const drive = (x, y) => { if (driving === null) return; sendOSC(driving[0], x); sendOSC(driving[1], y); };
  const chained = env.onValueChanged;
  env.onValueChanged = key => {
    if (chained) chained(key);
    if (key === "touch") {
      if (self.values.touch) {
        driving = stick();
        held = driving !== null;
        if (held) {
          sendOSC(driving[2], "speed"); sendOSC(driving[3], "speed");
          drive(shaped(self.values.x), shaped(self.values.y));
        }
      } else if (held) {
        held = false;
        self.values.x = 0.5; self.values.y = 0.5;
        drive(0, 0);
        driving = null;
      }
    } else if ((key === "x" || key === "y") && held) drive(shaped(self.values.x), shaped(self.values.y));
  };
  function centre() { if (!self.values.touch && stick() !== null) { self.values.x = 0.5; self.values.y = 0.5; } }
  const notified = env.onReceiveNotify, received = env.onReceiveOSC;
  if (notified) env.onReceiveNotify = (key, value) => { notified(key, value); centre(); };
  if (received) env.onReceiveOSC = message => { const done = received(message); centre(); return done; };
};

B.SPRING = (self, env) => {
  let springs = null, driving = null;
  function spring() {
    if (springs === null) springs = split((/spring:(\S+)/.exec(self.tag || "") || ["", ""])[1]);
    const msgs = self.messages.OSC;
    for (let i = 0; i < springs.length; i++) if (springs[i] !== "-" && msgs[i] !== undefined && msgs[i].enabled) return springs[i];
    return null;
  }
  const chained = env.onValueChanged;
  env.onValueChanged = key => {
    if (chained) chained(key);
    if (key !== "touch") return;
    if (self.values.touch) driving = spring();
    else if (driving !== null) {
      const address = driving;
      driving = null;
      if (address.endsWith("/reset")) { sendOSC(address); return; }     // no speed: back to its saved value (#688)
      if (spring() === address) self.values.x = 0.5;
      sendOSC(address, 0);
    }
  };
};

B.HOLD = (self, env) => {          // a button held to act (#688): its ring fills, then it sends
  let wait = null, toggles = false, plays = [], ring = null, pressed = null, sent = false, quiet = false;
  const states = {}, was = {...env};
  function playing() {
    if (wait === null) {
      const m = /hold:([\d.]+):([a-z]+):(\S+)/.exec(self.tag || "") || ["", "0", "", ""];
      wait = tonum(m[1]) ?? 0; toggles = m[2] === "toggle"; plays = split(m[3]);
    }
    const msgs = self.messages.OSC, per = msgs.length / Math.max(1, plays.length);
    for (let i = 0; i < plays.length; i++) if (plays[i] !== "-" && msgs[i * per] !== undefined && msgs[i * per].enabled) return plays[i];
    return null;
  }
  const fill = v => { ring = ring || self.parent.findByName(self.name + "_ring"); if (ring) ring.values.x = v; };
  function lit() {
    if (pressed !== null) return;
    const a = playing();
    quiet = true; self.values.x = toggles && a !== null && states[lower(a)] ? 1 : 0; quiet = false;
  }
  env.init = () => { if (was.init) was.init(); fill(0); };
  env.onValueChanged = key => {
    if (quiet) return;
    if (was.onValueChanged) was.onValueChanged(key);
    if (key === "touch") {
      if (self.values.touch) { pressed = getMillis(); sent = false; } else { pressed = null; fill(0); lit(); }
    } else if (key === "x") lit();
  };
  env.onReceiveOSC = message => {
    playing();
    const path = lower(message[0]), arg = message[1][0];
    if (plays.some(a => lower(a) === path)) {
      if (arg !== undefined) states[path] = (tonum(arg.value) ?? 0) > 0.5;
      lit();
      return true;
    }
    return was.onReceiveOSC ? was.onReceiveOSC(message) : false;
  };
  env.update = () => {
    if (was.update) was.update();
    if (pressed === null || sent) return;
    const a = playing(), t = wait > 0 ? (getMillis() - pressed) / (wait * 1000) : 1;
    if (t < 1) { fill(t); return; }
    sent = true; fill(1);
    if (a === null) return;
    if (!toggles) { sendOSC(a); return; }
    const on = !states[lower(a)];
    states[lower(a)] = on;
    sendOSC(a, on ? 1 : 0);
  };
  env.retargeted = () => { if (was.retargeted) was.retargeted(); pressed = null; fill(0); lit(); };
};

B.COLOUR = (self, env) => {        // a control in a colour of its own (#688): pointed at a tab without the tab's colour
  const coloured = env.onReceiveNotify;
  env.onReceiveNotify = (key, value) => { if (coloured) coloured(key, key === "target" ? value.slice(0, 2) : value); };
};

B.COLOUR_PAD = (self, env) => {    // an XY pad that picks a colour (#688): hue across, black to white upwards; a picker's saturation and saved colours (#867)
  let plays = null, quiet = false, sat = null, swatch = null;       // swatch: the button that opens its panel
  const heard = {}, was = {...env}, within = v => Math.max(0, Math.min(1, v));      // heard: what is picked, [hue, saturation, lightness]
  function playing() {
    if (plays === null) plays = split((/colour:(\S+)/.exec(self.tag || "") || ["", ""])[1]);
    const msgs = self.messages.OSC;
    for (let i = 0; i < plays.length; i++) if (plays[i] !== "-" && msgs[i] !== undefined && msgs[i].enabled) return plays[i];
    return null;
  }
  function saturation() {
    if (sat === null) sat = self.parent.findByName(self.name + "_sat") || false;
    return sat;
  }
  function mixed([hue, s, l]) {
    const h = hue * 6;
    return [within(Math.abs(h - 3) - 1), within(2 - Math.abs(h - 2)), within(2 - Math.abs(h - 4))]
      .map(c => l <= 0.5 ? c * l * 2 : c + (1 - c) * (l * 2 - 1)).map(c => within(l + s * (c - l)));
  }
  function picked(c, before) {
    const now = mixed(before);
    if (Math.max(...c.map((v, i) => Math.abs(v - now[i]))) < 0.003) return before;      // the same, as the host rounds it
    const most = Math.max(...c), least = Math.min(...c), d = most - least, l = (most + least) / 2;
    if (d === 0) return [before[0], l === 0 || l === 1 ? before[1] : 0, l];
    let h = most === c[0] ? (c[1] - c[2]) / d : most === c[1] ? 2 + (c[2] - c[0]) / d : 4 + (c[0] - c[1]) / d;
    if (h < 0) h += 6;
    return [h / 6, within(d / (1 - Math.abs(2 * l - 1))), l];
  }
  function drawn(p) {
    const c = mixed(p), low = Math.max(0, 0.2 - Math.max(...c)), lit = c.map(v => v + low);
    self.color = Color(...lit);
    if (saturation()) sat.notify("shown", [p[1], ...lit]);
    if (swatch === null) swatch = self.parent.parent && self.parent.parent.findByName(self.name + "_swatch") || false;
    if (swatch) swatch.notify("shown", [p[1], ...lit]);
  }
  const at = a => heard[lower(a)] || [self.values.x, 1, self.values.y];
  function show() {
    const a = playing(), p = a !== null ? heard[lower(a)] : undefined;
    if (!p || self.values.touch || (saturation() && sat.values.touch)) return;
    quiet = true;
    self.values.x = p[0]; self.values.y = p[2];
    quiet = false;
    drawn(p);
  }
  function send(a, p) {
    heard[lower(a)] = p;
    drawn(p);
    sendOSC(a, ...mixed(p));
  }
  env.onValueChanged = key => {
    if (quiet || (key !== "x" && key !== "y")) return;
    const a = playing();
    if (a !== null) send(a, [self.values.x, saturation() ? at(a)[1] : 1, self.values.y]);
  };
  env.onReceiveOSC = message => {
    playing();
    const path = lower(message[0]), arg = message[1][0];
    if (plays.some(a => lower(a) === path)) {
      const c = unhex(arg);
      if (c) heard[path] = picked(c, at(path));
      show();
      return true;
    }
    return was.onReceiveOSC ? was.onReceiveOSC(message) : false;
  };
  env.onReceiveNotify = (key, value) => {
    if (was.onReceiveNotify) was.onReceiveNotify(key, key === "target" ? value.slice(0, 2) : value);
    if (key === "target") { show(); return; }
    const a = playing();
    if (a === null) return;
    const p = at(a);
    if (key === "saturation") send(a, [p[0], value, p[2]]);
    else if (key === "pick") { send(a, picked(value, p)); show(); }
    else if (key === "store") sendOSC(value, ...mixed(p));
  };
};
function unhex(arg) {              // the host's colour, "#rrggbb", as [r, g, b]; null for anything else
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(String(arg !== undefined ? arg.value : ""));
  return m && [1, 2, 3].map(i => parseInt(m[i], 16) / 255);
}

B.SWATCH = (self, env) => {        // a colour's button: in the colour its pad shows, it opens the picker's panel
  let quiet = false;
  const base = self.name.replace(/_swatch$/, ""), panel = () => self.parent.findByName(base + "_picker_panel");
  env.onValueChanged = key => {
    if (key === "x") {                    // filled, whether it is pressed or not
      if (quiet) return;
      quiet = true; self.values.x = 1; quiet = false;
    } else if (key === "touch" && self.values.touch) {
      const p = panel(), bar = root.findByName("bar");
      if (!p) return;
      p.visible = !p.visible;
      if (p.visible && bar) bar.notify("opened", p.name);
    }
  };
  env.onReceiveNotify = (key, value) => {
    if (key === "shown") { self.color = Color(value[1], value[2], value[3]); return; }
    const p = panel();
    if (key !== "target" || !p) return;
    p.visible = false;
    for (const child of p.children) child.notify("target", value);
    const pad = p.findByName(base), name = self.parent.findByName(base + "_name");
    self.visible = !pad || (pad.tag || "").charAt(value[0] - 1) === "1";
    if (name) name.visible = self.visible;
  };
};

B.SATURATION = (self, env) => {    // a colour pad's saturation (#867), the fader beside it: moved, it tells the pad
  let quiet = false;
  const pad = () => plays(self, self.parent.findByName(self.name.replace(/_sat$/, "")));
  env.onValueChanged = key => {
    const p = pad();
    if (!quiet && key === "x" && p) p.notify("saturation", self.values.x);
  };
  env.onReceiveNotify = (key, value) => {
    if (key === "shown") {
      self.color = Color(value[1], value[2], value[3]);
      if (self.values.touch) return;
      quiet = true; self.values.x = value[0]; quiet = false;
    } else if (key === "target") {
      const p = pad();
      self.visible = !p || (p.tag || "").charAt(value[0] - 1) === "1";
    }
  };
};

B.SAVED_COLOUR = (self, env, text) => {    // one of the patch's saved colours (#867), under a colour pad: tapped it is picked, held it is stored
  const HOLD = +param(text, /local HOLD = (\S+)/, 0.6);
  let saved = null, pressed = null, stored = false, quiet = false;
  const pad = () => plays(self, self.parent.findByName(self.name.replace(/_colour\d$/, "")));
  const drawn = () => { if (saved) self.color = Color(...saved); };
  env.onValueChanged = key => {
    if (key === "x") {                    // filled, whether it is pressed or not
      if (quiet) return;
      quiet = true; self.values.x = 1; quiet = false;
    } else if (key === "touch") {
      const p = pad();
      if (self.values.touch) { pressed = getMillis(); stored = false; return; }
      if (pressed !== null && !stored && saved && p) p.notify("pick", saved);
      pressed = null;
      drawn();
    }
  };
  env.update = () => {
    const p = pad();
    if (pressed === null || stored || !p) return;
    const t = Math.min(1, (getMillis() - pressed) / (HOLD * 1000)), to = [p.color.r, p.color.g, p.color.b];
    if (t < 1) { if (saved) self.color = Color(...saved.map((v, i) => v + (to[i] - v) * t)); return; }
    stored = true; saved = to;
    drawn();
    p.notify("store", self.tag);
  };
  env.onReceiveOSC = message => {
    if (lower(message[0]) !== lower(self.tag || "")) return false;
    saved = unhex(message[1][0]) || saved;
    if (pressed === null || stored) drawn();
    return true;
  };
  env.onReceiveNotify = (key, value) => {
    if (key !== "target") return;
    pressed = null;
    drawn();
    const p = pad();
    self.visible = !p || (p.tag || "").charAt(value[0] - 1) === "1";
  };
};

// The page's own, for a control whose script plays another (a wheel or a zoom rocker's button, its fader): while this one is
// touched the host's feedback leaves that one alone, and at the release it settles on the host's value, as a touched
// control does (feedback.js). TouchOSC is sent no value back by the host, so its scripts have no such care to take.
function plays(self, f) {
  if (f && self.plays !== f) { self.plays = f; (f.players = f.players || new Set()).add(self); }
  return f;
}

B.ROCKER = (self, env, text) => {  // a zoom rocker's button (#688): nudges the fader beside it, and again while held
  const HOLD = +param(text, /local HOLD = (\d+)/, 400);
  let name = null, step = 0, every = 0, due = null;
  function fader() {
    if (name === null) {
      const m = /^rocker (\S+) (\S+) (\S+)/.exec(self.tag || "");
      if (m) { name = m[1]; step = tonum(m[2]) ?? 0; every = tonum(m[3]) ?? 0; }
    }
    return name === null ? null : plays(self, self.parent.findByName(name));
  }
  function nudge() {
    const f = fader();
    if (f) f.values.x = Math.max(0, Math.min(1, f.values.x + step));
  }
  env.onValueChanged = key => {
    if (key !== "x") return;
    if (self.values.x > 0.5) { nudge(); due = getMillis() + HOLD; } else due = null;
  };
  env.update = () => {
    if (due === null || every <= 0) return;
    const now = getMillis();
    if (now < due) return;
    nudge();
    due = now + every;
  };
  env.onReceiveNotify = (key, value) => {
    if (key !== "target") return;
    const f = fader();
    if (value[2] !== undefined) self.color = Color(value[2], value[3], value[4]);
    const has = !f || (f.tag || "").charAt(value[0] - 1) === "1";
    self.visible = has;
    const l = self.parent.findByName(self.name + "_label");
    if (l) l.visible = has;
  };
};

B.WHEEL = (self, env, text) => {   // a wheel (#688): a drag along it nudges the fader beside it, endlessly; two taps reset
  const m = /local TAP, GAP, STILL, JUMP = (\d+), (\d+), (\S+), (\d+)/.exec(text) || [0, 250, 300, 0.03, 40];
  const TAP = +m[1], GAP = +m[2], STILL = +m[3], JUMP = +m[4];
  let name = null, sensitivity = 0, resets = false;
  let last = null, jumped = -1000, down = null, tapped = null, travelled = 0, quiet = false;
  self.turned = 0;                  // the page's own: how far it has turned, for its lines (draw.js)
  function fader() {
    if (name === null) {
      const w = /^wheel (\S+) (\S+) (\S+)/.exec(self.tag || "");
      if (w) { name = w[1]; sensitivity = tonum(w[2]) ?? 0; resets = w[3] === "1"; }
    }
    return name === null ? null : plays(self, self.parent.findByName(name));
  }
  function reset() {
    const f = fader();
    if (!f || !resets) return;
    const list = split((/reset:(\S+)/.exec(f.tag || "") || ["", ""])[1]), msgs = f.messages.OSC;
    for (let i = 0; i < list.length; i++) {
      if (list[i] !== "-" && msgs[i] !== undefined && msgs[i].enabled) { sendOSC(list[i] + "/reset"); return; }
    }
  }
  function touched(on) {
    const now = getMillis();
    if (on) {
      down = now; travelled = 0; last = null;
      if (now - jumped < JUMP) last = self.values.x;
      return;
    }
    const tap = down !== null && now - down <= TAP && travelled <= STILL;
    if (!tap) tapped = null;
    else if (tapped !== null && down - tapped <= GAP) { tapped = null; reset(); }
    else tapped = now;
    down = null; last = null;
    quiet = true; self.values.x = 0.5; quiet = false;
  }
  env.onValueChanged = key => {
    if (key === "touch") touched(self.values.touch);
    else if (key === "x" && !quiet) {
      const x = self.values.x;
      if (!self.values.touch) jumped = getMillis();
      else if (last === null) last = x;
      else {
        const f = fader(), by = x - last;
        last = x; travelled += Math.abs(by);
        if (f) {
          const was = f.values.x;
          f.values.x = Math.max(0, Math.min(1, was + by * sensitivity));
          if (f.values.x !== was) self.turned += by;            // its lines turn while the value moves, and stop at its ends
        }
      }
    }
  };
  env.onReceiveNotify = (key, value) => {
    if (key !== "target") return;
    const f = fader();
    if (value[2] !== undefined) self.color = Color(value[2], value[3], value[4]);
    self.visible = !f || (f.tag || "").charAt(value[0] - 1) === "1";
  };
};

B.AUTO = (self, env) => {          // the shade over a camera's focus while its autofocus is on (#865)
  let modes = null, active = 1;
  const autos = {};
  function parse() {
    modes = split(param(self.tag || "", /auto:(\S+)/, "")).map((entry, i) => {
      const m = /^(.*?)=(\d)$/.exec(entry);
      autos[i + 1] = !!m && m[2] === "1";
      return lower(m ? m[1] : "-");
    });
  }
  function show() {
    self.visible = autos[active] === true;
    const l = self.parent.findByName(self.name + "_label");
    if (l) l.visible = self.visible;
  }
  env.init = () => { parse(); show(); };
  env.onReceiveNotify = (key, value) => {
    if (key !== "target") return;
    if (modes === null) parse();
    active = value[0];
    show();
  };
  env.onReceiveOSC = message => {
    if (modes === null) parse();
    const path = lower(message[0]), arg = message[1][0];
    let ours = false;
    modes.forEach((address, i) => {
      if (path !== address) return;
      ours = true;
      if (arg !== undefined) autos[i + 1] = lower(String(arg.value)) === "auto";
    });
    if (ours) show();
    return ours;
  };
};

B.CAMERA = (self, env) => {        // shows a PTZ camera's panel beside it while the tab's output routes its input
  let crosspoints = [], routed = {}, active = 1, input = null;
  function parse() {
    crosspoints = [];
    for (const w of words(self.tag)) {
      const m = /^(.*?)=(\d+)$/.exec(w);
      if (m) { crosspoints.push(m[1]); routed[crosspoints.length] = +m[2]; }
    }
    input = tonum(param(self.tag, /input (\d+)$/, null));
  }
  const panel = () => self.parent.findByName(self.name.replace(/_routes$/, ""));
  const show = () => { const p = panel(); if (p) p.visible = routed[active] === input; };
  env.init = () => { parse(); show(); };
  env.onReceiveNotify = (key, value) => {
    if (key !== "target") return;
    if (input === null) parse();
    active = value[0];
    const p = panel();
    if (p && value[2] !== undefined) {
      for (const c of p.children) if (!c.name.endsWith("_swatch") && (c.interactive || c.name.includes("_card") || p.findByName(c.name + "_wheel") || p.findByName(c.name + "_up"))) c.color = Color(value[2], value[3], value[4], c.color.a);
    }
    show();
  };
  env.onReceiveOSC = message => {
    if (input === null) parse();
    const path = lower(message[0]), arg = message[1][0];
    for (let t = 1; t <= crosspoints.length; t++) {
      if (path !== lower(crosspoints[t - 1])) continue;
      if (arg !== undefined && tonum(arg.value) !== null) { routed[t] = round(tonum(arg.value)); if (t === active) show(); }
      return true;
    }
    return false;
  };
};

B.POPOUT = (self, env) => {        // a Source panel's button for the panel of what its tab's output routes (its colours, ...)
  let crosspoints = [], routed = {}, panels = {}, names = {}, labels = null, active = 1, open = false, pointed = null;
  function parse() {
    crosspoints = [];
    for (const line of lines(self.tag)) {
      const m = /^(\d+) (\S+) (\d+) (\d+) (\S+) (.*)$/.exec(line);
      if (m) { panels[+m[1]] = [m[2], +m[3], +m[4], m[5]]; names[+m[1]] = m[6]; }
      else if (line.startsWith("labels ")) labels = lower(line.slice(7));
      else for (const w of words(line)) {
        const c = /^(.*?)=(\d+)$/.exec(w);
        if (c) { crosspoints.push(c[1]); routed[crosspoints.length] = +c[2]; }
      }
    }
  }
  const find = name => self.parent.findByName(name) || root.findByName(name, true);
  function show() {
    const n = routed[active], mine = panels[n];
    if (!mine) open = false;
    self.visible = !!mine;
    const l = self.parent.findByName(self.name + "_label");
    if (l) l.visible = !!mine;
    for (const other of Object.values(panels)) {
      if (open && other[0] === mine[0]) continue;
      const p = find(other[0]);
      if (p) p.visible = false;
    }
    if (!open) { pointed = null; return; }
    const p = find(mine[0]);
    if (!p) return;
    const heading = p.findByName(mine[0] + "_heading");
    if (heading) heading.values.text = names[n] || "";
    if (pointed !== n) {
      pointed = n;
      const c = self.color;
      for (const k of p.children) {
        if (mine[2] > 1) k.notify("target", [mine[1], mine[2], c.r, c.g, c.b]);
        else if (k.name.includes("_card")) k.color = Color(c.r, c.g, c.b, k.color.a);
      }
      sendOSC("/lumensynth/sync", ...mine[3].split(","));
    }
    p.visible = true;
  }
  env.init = () => { parse(); show(); };
  env.onValueChanged = key => {
    if (key !== "x" || self.values.x < 0.5) return;
    if (!crosspoints.length) parse();
    open = !open;
    show();
    const bar = root.findByName("bar");
    if (open && bar) bar.notify("opened", self.name);
  };
  env.onReceiveNotify = (key, value) => {
    if (!crosspoints.length) parse();
    if (key === "close") open = false;
    else if (key === "target") {
      active = value[0];
      if (value[2] !== undefined) self.color = Color(value[2], value[3], value[4]);
      pointed = null;
    } else return;
    show();
  };
  env.onReceiveOSC = message => {
    if (!crosspoints.length) parse();
    const path = lower(message[0]), arg = message[1][0];
    if (path === labels) {
      message[1].forEach((a, i) => { if (names[i + 1] !== undefined) names[i + 1] = String(a.value); });
      if (open) show();
      return true;
    }
    for (let t = 1; t <= crosspoints.length; t++) {
      if (path !== lower(crosspoints[t - 1])) continue;
      if (arg !== undefined && tonum(arg.value) !== null) { routed[t] = round(tonum(arg.value)); if (t === active) show(); }
      return true;
    }
    return false;
  };
};

B.POPOUT_CLOSE = (self, env) => {
  env.onValueChanged = key => {
    if (key !== "x" || self.values.x < 0.5) return;
    const b = self.parent.parent.findByName(self.tag) || root.findByName(self.tag, true);
    if (b) b.notify("close");
  };
};

B.TIMING = (self, env) => {        // the Timing popout's button and its Close
  env.onValueChanged = key => {
    if (key !== "x" || self.values.x < 0.5) return;
    const p = self.parent.findByName(self.tag) || root.findByName(self.tag, true), bar = root.findByName("bar");
    if (!p) return;
    p.visible = !p.visible;
    if (p.visible && bar) bar.notify("opened", self.tag);
  };
};

B.XY_PANEL = (self, env) => {
  let id = null, dests = null, names = [];
  function parse() {
    names = [];
    lines(self.tag).forEach((line, k) => {
      if (k === 0) { const m = /^(\S+)\s+(\S+)/.exec(line); if (m) { id = m[1]; dests = m[2]; } }
      else names.push(line);
    });
  }
  env.init = () => parse();
  env.onReceiveNotify = (key, value) => {
    if (id === null) parse();
    const panel = self.parent.findByName(dests);
    if (key === "pick") {
      for (const child of self.children) child.notify("target", value);
      const heading = self.findByName(self.name + "_heading");
      const named = panel && panel.findByName(dests.replace(/s$/, "") + value[0] + "_label");
      const text = named ? named.values.text : names[value[0] - 1] || "";
      if (heading) heading.values.text = text + ": pick a source";
      self.visible = true;
      if (panel) panel.visible = false;
      sendOSC(SYNC, id);
    } else if (key === "back") {
      self.visible = false;
      if (panel) panel.visible = true;
    }
  };
};

B.XY_DEST = (self, env) => {
  env.onValueChanged = key => {
    if (key !== "x" || self.values.x <= 0) return;
    const w = words(self.tag);
    const sources = self.parent.parent.findByName(w[2]);
    const c = self.color;
    if (sources) sources.notify("pick", [tonum(w[0]), tonum(w[1]), c.r, c.g, c.b]);
  };
};

B.XY_BACK = (self, env) => {
  env.onValueChanged = key => { if (key === "x" && self.values.x > 0) self.parent.notify("back"); };
};

B.XY_SHOWS = (self, env) => {
  let address = null, labels = null, routed = 0, names = [];
  const show = () => { self.values.text = names[routed - 1] ?? ""; };
  env.onReceiveOSC = message => {
    if (address === null) { const m = /^(\S+)\s+(\S+)/.exec(self.tag); if (m) { address = m[1]; labels = m[2]; } }
    const path = lower(message[0]);
    if (address !== null && path === lower(address)) {
      const arg = message[1][0];
      routed = arg !== undefined && tonum(arg.value) !== null ? round(tonum(arg.value)) : 0;
    } else if (labels !== null && path === lower(labels)) names = message[1].map(a => tostr(a.value));
    else return false;
    show();
    return true;
  };
};

B.TEXT = (self, env, text) => {      // touchosc_wire.text_script: a label renamed while served
  const m = /self\.values\.text = \[(=*)\[([\s\S]*?)\]\1\]/.exec(text);
  env.init = () => { if (m) self.values.text = m[2]; };
};

// Each Lua script's first line, which marks it in a control's script (a test checks them against
// touchosc_export.py's *_SCRIPT, and that each has a port above).
const MARKERS = [
  ["CHOICE", "-- A row of choices for MagicLumenSynth."],
  ["SPARE", "-- A grid's last line of one choice for MagicLumenSynth"],
  ["SWITCH", "-- A row that switches its card on for MagicLumenSynth"],
  ["PICK", "-- A picker's line of choices for MagicLumenSynth"],
  ["BUS", "-- A Bus router's Program or Preview row for MagicLumenSynth"],
  ["PICKED", "-- What a picker is on, on its button, for MagicLumenSynth"],
  ["SWITCHED", "-- A Bypass that a row of choices lifts for MagicLumenSynth"],
  ["OFF", "-- A grid's Bypass for MagicLumenSynth:"],
  ["TARGET", "-- A control on a page shared by several Groups"],
  ["MEMORY", "-- Remembered values (after TARGET_SCRIPT)"],
  ["DOUBLE_TAP", "-- Double-tap to reset"],
  ["TAB", "-- A tab row (MagicLumenSynth#534)"],
  ["ROOT", "-- MagicLumenSynth's layout: ask the host for every value"],
  ["CARD", "-- A module's card for MagicLumenSynth"],
  ["BYPASS", "-- A module's Bypass for MagicLumenSynth"],
  ["MENU", "-- A top bar's button or a menu's tile for MagicLumenSynth"],
  ["BAR", "-- MagicLumenSynth's top bar"],
  ["ARMED", "-- A Take for MagicLumenSynth:"],
  ["LABEL", "-- A label that follows MagicLumenSynth's names"],
  ["LIT", "-- MagicLumenSynth's Blackout:"],
  ["CROSSPOINT", "-- A Matrix crosspoint's button for MagicLumenSynth."],
  ["SALVO", "-- A Salvo's button for MagicLumenSynth"],
  ["NEST_BUTTON", "-- A Nest page's button for MagicLumenSynth"],
  ["NEST_FADER", "-- A Nest page's fader for MagicLumenSynth"],
  ["PRESET", "-- A Nest page's PTZ preset button for MagicLumenSynth"],
  ["JOYSTICK", "-- A PTZ head's XY pad as a joystick for MagicLumenSynth"],
  ["SPRING", "-- A fader that springs back for MagicLumenSynth"],
  ["HOLD", "-- A button held to act for MagicLumenSynth"],
  ["COLOUR", "-- A control in a colour of its own for MagicLumenSynth"],
  ["COLOUR_PAD", "-- A colour pad for MagicLumenSynth"],
  ["SWATCH", "-- A colour's button for MagicLumenSynth"],
  ["SATURATION", "-- A colour pad's saturation for MagicLumenSynth"],
  ["SAVED_COLOUR", "-- One of the patch's saved colours for MagicLumenSynth"],
  ["ROCKER", "-- A zoom rocker's button for MagicLumenSynth"],
  ["WHEEL", "-- A wheel for MagicLumenSynth"],
  ["AUTO", "-- A camera's focus while its autofocus is on, for MagicLumenSynth"],
  ["CAMERA", "-- A Nest page's PTZ camera panel for MagicLumenSynth"],
  ["POPOUT", "-- A Nest page's popout button for MagicLumenSynth"],
  ["POPOUT_CLOSE", "-- A Nest page's popout's Close for MagicLumenSynth"],
  ["TIMING", "-- Shows and hides a panel for MagicLumenSynth"],
  ["XY_PANEL", "-- A modal XY router panel's sources for MagicLumenSynth"],
  ["XY_DEST", "-- A modal XY router panel's destination button for MagicLumenSynth"],
  ["XY_BACK", "-- A modal XY router panel's Back"],
  ["XY_SHOWS", "-- What a destination shows, on its button"],
  ["TEXT", "function init()\n  self.values.text = ["],
];
const BACK = 'self.parent:notify("back")';          // XY_SOURCE_SCRIPT: NEST_BUTTON_SCRIPT's, back to the destinations
function parts(text) {                                // [[behaviour, its text from its marker on]], in the script's order
  const found = [];
  for (const [name, mark] of MARKERS) {
    const at = text.indexOf(mark);
    if (at < 0) continue;
    found.push([at, name === "NEST_BUTTON" && text.includes(BACK) ? "XY_SOURCE" : name]);
  }
  found.sort((a, b) => a[0] - b[0]);
  return found.map(([at, name], i) => [name, text.slice(at, i + 1 < found.length ? found[i + 1][0] : undefined)]);
}
const unknown = new Set();
function attach(node) {             // the control's script, as its ports: a fresh env (TouchOSC starts it again)
  const text = node.props.script || "";
  node.env = null;
  if (!text) return;
  const env = {};
  const found = parts(text);
  if (!found.length && !unknown.has(text)) { unknown.add(text); console.warn("no port of a script:", text.slice(0, 120)); }
  for (const [name, part] of found) B[name](node, env, part);
  for (const k in env) {            // a script's error stops that call alone, as TouchOSC's does
    const fn = env[k];
    if (typeof fn === "function") env[k] = (...a) => { try { return fn(...a); } catch (e) { console.error(node.name, k, e); } };
  }
  node.env = env;
}
window.__lumen = {B, MARKERS, parts, get root() { return root; }, receive: (a, v) => receive(a, v)};    // tests
