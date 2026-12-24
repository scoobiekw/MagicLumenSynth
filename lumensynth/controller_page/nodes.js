// ------------------------------------------------------------ the layout's nodes, as TouchOSC's scripts see them
const TYPES = {0: "BOX", 1: "BUTTON", 2: "LABEL", 3: "TEXT", 4: "FADER", 5: "XY", 6: "RADIAL", 7: "ENCODER", 8: "RADAR",
               9: "RADIO", 100: "GROUP", 101: "PAGER", 102: "GRID"};
const PARTIAL_CONSTANT = 0, PARTIAL_VALUE = 1, CONVERSION_FLOAT = 2, CONVERSION_STRING = 3;
const RISE = 1;
let root = null, scripts = [], version = null, epoch = null, title = "MagicLumenSynth";
let byId = new Map();               // node id -> Node
let listeners = new Map();          // lower-case address -> [Node] whose messages receive it
let updating = [];                  // Nodes whose script has update()
let thumbs = {};                    // instance id -> its thumbnail's version (the host's "thumbs", #768)

class Node {
  constructor(raw, parent) {
    this.parent = parent;
    this.id = raw[0];
    this.type = TYPES[raw[1]] || "BOX";
    this.props = {};
    this.children = [];
    this.vals = {};
    this.text = undefined;          // the text the layout gives it, whatever its value is now
    this.el = null;
    this.env = null;
    this.pictureId = null;          // the instance whose thumbnail it shows (a script picks it from its THUMB)
    this.stepPictures = [];         // a RADIO's: each step's, or null
    this.failedSrc = null;          // a picture's URL that didn't load: not asked for again
    this.load(raw, true);
    this.children = raw[5].map(c => new Node(c, this));
  }
  load(raw, fresh) {                // properties, values' defaults and messages from the tree (a "u" keeps the values)
    this.props = {};
    for (const [kind, key, v] of raw[2]) {
      this.props[key] = key === "script" && typeof v === "number" ? (scripts[v] || "")
                      : kind === "c" ? Color(v[0], v[1], v[2], v[3])
                      : kind === "r" ? {x: v[0], y: v[1], w: v[2], h: v[3]} : v;
    }
    this.frameObj = null;
    for (const [key, , , def] of raw[3]) {
      if (key === "text") this.text = String(def);
      if (fresh || !(key in this.vals)) this.vals[key] = key === "touch" ? false : key === "text" ? String(def) : (tonum(def) ?? 0);
    }
    this.messages = {OSC: raw[4][1].map(m => ({
      enabled: !!m[0], send: !!m[1], receive: !!m[2], triggers: m[6] || [],
      path: m[7] || [], args: m[8] || [],
      get address() { return this.path.map(p => p[0] === PARTIAL_CONSTANT ? String(p[2]) : "").join(""); },
    }))};
  }
  // TouchOSC's properties
  get name() { return this.props.name || ""; }
  get tag() { return this.props.tag || ""; }
  set tag(v) { this.props.tag = String(v); }
  get visible() { return this.props.visible !== false; }
  set visible(v) { if (this.props.visible !== !!v) { this.props.visible = !!v; redraw(this); } }
  get outline() { return !!this.props.outline; }
  set outline(v) { if (this.props.outline !== !!v) { this.props.outline = !!v; redraw(this); } }
  get interactive() { return !!this.props.interactive; }
  set interactive(v) { if (this.props.interactive !== !!v) { this.props.interactive = !!v; redraw(this); } }
  get color() { const c = this.props.color || Color(1, 1, 1); return Color(c.r, c.g, c.b, c.a); }
  set color(c) { this.props.color = Color(c.r, c.g, c.b, c.a); redraw(this); }
  // not TouchOSC's: the instance whose thumbnail the button shows (#768), or null
  get picture() { return this.pictureId; }
  set picture(id) { id = id || null; if (this.pictureId !== id) { this.pictureId = id; redraw(this); } }
  get pictures() { return this.stepPictures.slice(); }
  set pictures(ids) {
    ids = (ids || []).map(id => id || null);
    if (ids.join("\n") !== this.stepPictures.join("\n") || ids.length !== this.stepPictures.length) { this.stepPictures = ids; redraw(this); }
  }
  // not TouchOSC's: how far a wheel has turned, in its own lengths (its script's port sets it: scripts.js, #688)
  get turned() { return this.turnedBy; }
  set turned(v) { if (this.turnedBy !== v) { this.turnedBy = v; redraw(this); } }
  get orientation() { return this.props.orientation ?? (this.type === "RADIO" ? 1 : 0); }     // TouchOSC's: 1 and 3 lie across
  get steps() { return this.props.steps || 1; }
  set steps(n) { this.props.steps = n; redraw(this); }
  get textSize() { return this.props.textSize; }
  set textSize(n) { this.props.textSize = n; redraw(this); }
  get textColor() { const c = this.props.textColor || Color(1, 1, 1); return Color(c.r, c.g, c.b, c.a); }
  set textColor(c) { this.props.textColor = Color(c.r, c.g, c.b, c.a); redraw(this); }
  get frame() {                     // self.frame.x = ... moves it
    if (!this.frameObj) {
      const node = this, f = this.props.frame || {x: 0, y: 0, w: 0, h: 0};
      this.frameObj = new Proxy(f, {set(t, k, v) { t[k] = +v; redraw(node); return true; }});
    }
    return this.frameObj;
  }
  get values() {
    const node = this;
    return new Proxy(this.vals, {
      get: (t, k) => t[k],
      set(t, k, v) { node.set(k, v, "script"); return true; },
    });
  }
  findByName(name, recursive) {
    for (const c of this.children) if (c.name === name) return c;
    if (recursive) for (const c of this.children) { const f = c.findByName(name, true); if (f) return f; }
    return null;
  }
  notify(key, value) { if (this.env && this.env.onReceiveNotify) this.env.onReceiveNotify(key, value); }

  // a value changed: by the hand ("touch"), a script ("script") or the host ("osc"). Its messages
  // that trigger on it send (not on the host's: TouchOSC sends none back), then the script hears of it.
  set(key, v, source) {
    const old = this.vals[key];
    if (key === "touch") v = !!v;
    else if (key === "text") v = tostr(v);
    else {
      v = tonum(v); if (v === null) return;
      if (this.type === "RADIO") v = Math.max(-1, Math.min(this.steps - 1, Math.floor(v)));
      else v = Math.max(0, Math.min(1, v));
    }
    if (old === v) return;
    this.vals[key] = v;
    redraw(this);
    if (source !== "osc") {
      for (const m of this.messages.OSC) {
        if (!m.enabled || !m.send) continue;
        if (!m.triggers.some(([tv, cond]) => tv === key && (cond !== RISE || (+v > +old)))) continue;
        sendMessage(m, this);
      }
    }
    if (this.env && this.env.onValueChanged) this.env.onValueChanged(key);
  }
}

function argOf(p, node) {           // an OSC message's partial as a value
  if (p[0] === PARTIAL_CONSTANT) return p[1] === CONVERSION_STRING ? String(p[2]) : (tonum(p[2]) ?? String(p[2]));
  const v = node.vals[p[2]];
  if (p[1] === CONVERSION_STRING) return tostr(v);
  return p[3] + (+v || 0) * (p[4] - p[3]);
}
function sendMessage(m, node) { put(m.address, m.args.map(p => argOf(p, node)), m.args.some(p => p[0] === PARTIAL_VALUE)); }
